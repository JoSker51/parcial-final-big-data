"""Publicación asíncrona de eventos a Kinesis (R1, R2).

La petición HTTP solo hace `queue.put_nowait(...)` (microsegundos) y responde. Un hilo de fondo por
proceso vacía la cola en lotes de hasta 500 registros con PutRecords y reintenta SOLO los registros
que Kinesis rechazó (throttling), reutilizando el mismo event_id: así no hay pérdidas ni duplicados.

Política distinta por tipo de evento (sección 5 del documento):
  * search_performed: si la cola está llena o se agotan los reintentos, se descarta y se cuenta.
    Perder una búsqueda es aceptable; frenar al usuario no.
  * reservation_*: se reintenta sin límite mientras el proceso viva. En producción esto se
    reemplaza por un outbox transaccional (ver documento): aquí el riesgo residual es que el proceso
    muera con eventos de reserva aún en memoria.
"""
import datetime as dt
import json
import logging
import queue
import threading
import time
import uuid

from . import config

log = logging.getLogger("publisher")

MAX_BATCH = 500
SEARCH_MAX_ATTEMPTS = 5


def now_ts() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_event(event_type: str, **fields) -> dict:
    return {"event_id": str(uuid.uuid4()), "event_type": event_type, "event_ts": now_ts(),
            "schema_version": 1, **fields}


def partition_key(e: dict) -> str:
    return e["session_id"] if e["event_type"] == "search_performed" else e["flight_id"]


class Publisher:
    def __init__(self, stream: str, region: str, enabled: bool = True):
        self.stream, self.region, self.enabled = stream, region, enabled
        self.q: "queue.Queue[tuple[dict, int]]" = queue.Queue(maxsize=50_000)
        self.stats = {"published": 0, "dropped_search": 0, "retried": 0}
        self._retry: list = []
        self._stop = threading.Event()
        self._thread = None
        self._client = None

    # ------------------------------------------------------------------ API used by the endpoints
    def publish(self, event: dict) -> None:
        """Never blocks the request. Searches are dropped when the queue is full."""
        try:
            self.q.put_nowait((event, 0))
        except queue.Full:
            if event["event_type"] == "search_performed":
                self.stats["dropped_search"] += 1
            else:                                   # a business event must not be lost: wait briefly
                self.q.put((event, 0), timeout=2)

    # ------------------------------------------------------------------ background thread
    def start(self):
        if not self.enabled:
            log.warning("publisher disabled (PUBLISH_ENABLED=0): events are only logged")
        self._thread = threading.Thread(target=self._run, name="kinesis-publisher", daemon=True)
        self._thread.start()

    def stop(self, timeout=5.0):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def _kinesis(self):
        if self._client is None:
            import boto3
            from botocore.config import Config
            self._client = boto3.client("kinesis", region_name=self.region,
                                        config=Config(retries={"max_attempts": 3, "mode": "standard"},
                                                      connect_timeout=2, read_timeout=5))
        return self._client

    def _take_batch(self):
        batch = self._retry[:MAX_BATCH]
        del self._retry[:MAX_BATCH]
        if batch:
            return batch
        try:
            batch.append(self.q.get(timeout=0.2))
        except queue.Empty:
            return batch
        deadline = time.monotonic() + 0.05           # up to 50 ms to fill the batch
        while len(batch) < MAX_BATCH:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            try:
                batch.append(self.q.get(timeout=left))
            except queue.Empty:
                break
        return batch

    def _run(self):
        backoff = 0.1
        while not (self._stop.is_set() and self.q.empty() and not self._retry):
            batch = self._take_batch()
            if not batch:
                continue
            if not self.enabled:
                for e, _ in batch:
                    log.info("event %s", json.dumps(e))
                continue
            try:
                resp = self._kinesis().put_records(
                    StreamName=self.stream,
                    Records=[{"Data": json.dumps(e, separators=(",", ":")).encode(), "PartitionKey": partition_key(e)}
                             for e, _ in batch])
                failed = [batch[i] for i, r in enumerate(resp["Records"]) if "ErrorCode" in r]
                self.stats["published"] += len(batch) - len(failed)
            except Exception as ex:                  # network / credentials: the whole batch failed
                log.warning("put_records failed: %s", ex)
                failed = batch
            if failed:
                self._requeue(failed)
                time.sleep(backoff)
                backoff = min(backoff * 2, 5.0)
            else:
                backoff = 0.1

    def _requeue(self, failed):
        """Failed records go to a private retry list (owned by this thread, so it can never block)."""
        for e, attempts in failed:
            if e["event_type"] == "search_performed" and attempts + 1 >= SEARCH_MAX_ATTEMPTS:
                self.stats["dropped_search"] += 1
                continue
            self.stats["retried"] += 1
            self._retry.append((e, attempts + 1))


publisher = Publisher(config.KINESIS_STREAM, config.AWS_REGION, config.PUBLISH_ENABLED)

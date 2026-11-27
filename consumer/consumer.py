"""Consumidor único del stream (un proceso systemd en la EC2).

Un solo lector alimenta los dos caminos:
  * Camino rápido: inserta (event_id, event_type, event_ts) de los eventos de la última hora en la
    tabla live_event de PostgreSQL; GET /analytics/live cuenta sobre ella por event_ts.
  * Landing zone: acumula los registros crudos y cada FLUSH_SECONDS escribe un objeto JSON-lines
    gzip en s3://BUCKET/raw/events/. Después de escribirlo guarda el checkpoint (número de
    secuencia) en PostgreSQL. Entrega "al menos una vez": si el proceso cae entre el PUT a S3 y el
    checkpoint, el lote se vuelve a escribir con el MISMO nombre (shard + primera/última secuencia),
    así que se sobrescribe en vez de duplicarse; los duplicados que aun así lleguen los quita el ETL.

Por qué un consumidor propio y no Firehose: ver documento, sección 5.3 (límite de 5 lecturas/s por
shard compartido entre lectores, costo y un servicio menos).
"""
import datetime as dt
import gzip
import json
import logging
import os
import signal
import time

import boto3
import psycopg

logging.basicConfig(level=logging.INFO, format="%(asctime)s consumer %(levelname)s %(message)s")
log = logging.getLogger()

STREAM = os.getenv("KINESIS_STREAM", "airline-events")
REGION = os.getenv("AWS_REGION", "us-east-1")
BUCKET = os.environ["BUCKET"]
PREFIX = os.getenv("RAW_PREFIX", "raw/events/")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://airline:airline@localhost:5432/airline")
FLUSH_SECONDS = int(os.getenv("FLUSH_SECONDS", "60"))     # R4 pide <= 5 min
POLL_SECONDS = float(os.getenv("POLL_SECONDS", "1.0"))    # 1 GetRecords/s por shard (límite: 5/s)
LIVE_KEEP_MINUTES = 60                                     # la ventana máxima de /analytics/live

kin = boto3.client("kinesis", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
running = True


def stop(*_):
    global running
    running = False


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)


def parse_ts(s):
    try:
        return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


class ShardReader:
    def __init__(self, db, shard_id):
        self.db, self.shard_id = db, shard_id
        self.buf, self.first_seq, self.last_seq = [], None, None
        self.last_flush = time.monotonic()
        row = db.execute("SELECT sequence_number FROM consumer_checkpoint WHERE shard_id = %s", (shard_id,)).fetchone()
        if row:
            it = kin.get_shard_iterator(StreamName=STREAM, ShardId=shard_id, ShardIteratorType="AFTER_SEQUENCE_NUMBER",
                                        StartingSequenceNumber=row[0])
        else:                                   # first start: everything still retained in the stream
            it = kin.get_shard_iterator(StreamName=STREAM, ShardId=shard_id, ShardIteratorType="TRIM_HORIZON")
        self.it = it["ShardIterator"]
        log.info("shard %s from %s", shard_id, row[0] if row else "TRIM_HORIZON")

    def poll(self):
        """One GetRecords call. Returns True if more records are waiting (caller should not sleep)."""
        try:
            r = kin.get_records(ShardIterator=self.it, Limit=10000)
        except kin.exceptions.ProvisionedThroughputExceededException:
            time.sleep(1)
            return False
        except kin.exceptions.ExpiredIteratorException:
            self.__init__(self.db, self.shard_id)
            return True
        self.it = r.get("NextShardIterator")
        recs = r["Records"]
        if recs:
            self._live(recs)
            for x in recs:
                self.buf.append(x["Data"])
            self.first_seq = self.first_seq or recs[0]["SequenceNumber"]
            self.last_seq = recs[-1]["SequenceNumber"]
        if self.buf and time.monotonic() - self.last_flush >= FLUSH_SECONDS:
            self.flush()
        return r.get("MillisBehindLatest", 0) > 0

    def _live(self, recs):
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=LIVE_KEEP_MINUTES)
        rows = []
        for x in recs:
            try:
                e = json.loads(x["Data"])
            except Exception:
                continue
            ts = parse_ts(e.get("event_ts", ""))
            if ts and ts >= cutoff and e.get("event_id"):      # old (replayed/late) events never enter
                rows.append((e["event_id"], e.get("event_type", "?"), ts))
        if rows:
            with self.db.cursor() as cur:
                cur.executemany("INSERT INTO live_event (event_id, event_type, event_ts) VALUES (%s,%s,%s) "
                                "ON CONFLICT (event_id) DO NOTHING", rows)
            self.db.commit()

    def flush(self):
        body = b"\n".join(d if isinstance(d, bytes) else d.encode() for d in self.buf) + b"\n"
        now = dt.datetime.now(dt.timezone.utc)
        key = f"{PREFIX}{now:%Y%m%dT%H%M%S}-{self.shard_id}-{self.first_seq}-{self.last_seq}.json.gz"
        s3.put_object(Bucket=BUCKET, Key=key, Body=gzip.compress(body), ContentType="application/json",
                      ContentEncoding="gzip")
        self.db.execute("INSERT INTO consumer_checkpoint (shard_id, sequence_number, updated_at) VALUES (%s,%s,now()) "
                        "ON CONFLICT (shard_id) DO UPDATE SET sequence_number = EXCLUDED.sequence_number, updated_at = now()",
                        (self.shard_id, self.last_seq))
        self.db.commit()
        log.info("flushed %d records to s3://%s/%s", len(self.buf), BUCKET, key)
        self.buf, self.first_seq = [], None
        self.last_flush = time.monotonic()


def main():
    db = psycopg.connect(DATABASE_URL)
    shards = [s["ShardId"] for s in kin.list_shards(StreamName=STREAM)["Shards"]
              if "EndingSequenceNumber" not in s["SequenceNumberRange"]]
    readers = [ShardReader(db, s) for s in shards]
    last_prune = 0.0
    while running:
        busy = False
        for rd in readers:
            busy |= rd.poll()
        if time.monotonic() - last_prune > 300:
            db.execute("DELETE FROM live_event WHERE event_ts < now() - make_interval(mins => %s)", (LIVE_KEEP_MINUTES,))
            db.commit()
            last_prune = time.monotonic()
        time.sleep(0.3 if busy else POLL_SECONDS)     # catching up: at most ~3 reads/s, leaves room for others
    for rd in readers:                      # graceful stop: do not leave records only in memory
        if rd.buf:
            rd.flush()


if __name__ == "__main__":
    while True:
        try:
            main()
            break
        except Exception:
            log.exception("consumer crashed; restarting in 5 s")
            time.sleep(5)

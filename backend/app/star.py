"""Orquestador del refresco del esquema estrella (POST /admin/refresh-star).

El ETL es SQL de Athena (CTAS) lanzado desde un hilo del backend: no hay cluster ni función que
arrancar, y el estado de cada corrida queda en la tabla etl_run de PostgreSQL, así que cualquier
proceso de uvicorn puede responder GET /admin/refresh-status.
"""
import datetime as dt
import logging
import threading
import time

from . import config
from .db import pool
from .star_sql import SOURCES, STAR

log = logging.getLogger("star")
STALE_MINUTES = 20


def _athena():
    import boto3
    return boto3.client("athena", region_name=config.AWS_REGION)


def run_sql(sql: str, timeout: int = 600) -> dict:
    a = _athena()
    qid = a.start_query_execution(QueryString=sql, QueryExecutionContext={"Database": config.ATHENA_DATABASE},
                                  WorkGroup=config.ATHENA_WORKGROUP)["QueryExecutionId"]
    t0 = time.time()
    while True:
        qe = a.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        st = qe["Status"]["State"]
        if st in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        if time.time() - t0 > timeout:
            a.stop_query_execution(QueryExecutionId=qid)
            raise TimeoutError(f"query {qid} still {st} after {timeout}s")
        time.sleep(0.5)
    if st != "SUCCEEDED":
        raise RuntimeError(f"{st}: {qe['Status'].get('StateChangeReason')} :: {sql[:120]}")
    return {"id": qid, "bytes": qe.get("Statistics", {}).get("DataScannedInBytes", 0),
            "ms": qe.get("Statistics", {}).get("TotalExecutionTimeInMillis", 0)}


def _cleanup_old_runs(run_id: str):
    """Deletes star/<table>/run=<old>/ folders: only the current run stays in S3."""
    import boto3
    s3 = boto3.client("s3", region_name=config.AWS_REGION)
    for table, _ in STAR:
        prefix = f"star/{table}/"
        old = []
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=config.BUCKET, Prefix=prefix):
            old += [{"Key": o["Key"]} for o in page.get("Contents", []) if f"/run={run_id}/" not in o["Key"]]
        for i in range(0, len(old), 1000):
            s3.delete_objects(Bucket=config.BUCKET, Delete={"Objects": old[i:i + 1000], "Quiet": True})


def _wait_for_older_runs(run_id: str):
    """Runs are serialized: DROP/CTAS of two runs must never interleave."""
    while True:
        with pool.connection() as c:
            n = c.execute("SELECT count(*) FROM etl_run WHERE state = 'RUNNING' AND run_id < %s", (run_id,)).fetchone()[0]
        if n == 0:
            return
        time.sleep(2)


def refresh(run_id: str):
    steps = []
    try:
        _wait_for_older_runs(run_id)
        fmt = {"bucket": config.BUCKET, "run": run_id}
        for sql in SOURCES:
            run_sql(sql.format(**fmt))
        for table, ctas in STAR:
            run_sql(f"DROP TABLE IF EXISTS {table}")
            r = run_sql(ctas.format(**fmt))
            steps.append(f"{table}: {r['ms']} ms, {r['bytes']} B")
            log.info("run %s %s", run_id, steps[-1])
        _cleanup_old_runs(run_id)
        _finish(run_id, "SUCCEEDED", "; ".join(steps))
    except Exception as ex:
        log.exception("refresh %s failed", run_id)
        _finish(run_id, "FAILED", f"{ex}"[:2000])


def _finish(run_id, state, detail):
    with pool.connection() as c:
        c.execute("UPDATE etl_run SET state = %s, finished_at = now(), detail = %s WHERE run_id = %s",
                  (state, detail, run_id))


def new_landing_data_since_last_success() -> bool:
    """True if the landing zone received objects after the start of the last successful run."""
    import boto3
    with pool.connection() as c:
        r = c.execute("SELECT max(started_at) FROM etl_run WHERE state = 'SUCCEEDED'").fetchone()
    if not r or r[0] is None:
        return True
    s3 = boto3.client("s3", region_name=config.AWS_REGION)
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=config.BUCKET, Prefix="raw/events/"):
        if any(o["LastModified"] > r[0] for o in page.get("Contents", [])):
            return True
    return False


def start_refresh(only_if_new: bool = False):
    """Starts a run unless one is already RUNNING (then returns that one): two refreshes never overlap.
    only_if_new=True is what the 10-minute timer uses: no new events, no Athena queries, no cost."""
    if only_if_new and not new_landing_data_since_last_success():
        return None, False
    with pool.connection() as c, c.transaction():
        c.execute("SELECT pg_advisory_xact_lock(4343)")
        c.execute("UPDATE etl_run SET state = 'FAILED', finished_at = now(), detail = 'stale' "
                  "WHERE state = 'RUNNING' AND started_at < now() - make_interval(mins => %s)", (STALE_MINUTES,))
        cur = c.execute("SELECT run_id FROM etl_run WHERE state = 'RUNNING'").fetchone()
        if cur and only_if_new:                 # the timer never piles up runs
            return cur[0], False
        # An explicit request while another run is in flight gets its OWN run, queued behind it: that run
        # may have started before the newest events landed, so reusing it could miss them.
        run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        c.execute("INSERT INTO etl_run (run_id, state) VALUES (%s, 'RUNNING')", (run_id,))
    threading.Thread(target=refresh, args=(run_id,), name=f"refresh-{run_id}", daemon=True).start()
    return run_id, True


def status():
    with pool.connection() as c:
        r = c.execute("SELECT run_id, state, started_at, finished_at, detail FROM etl_run "
                      "ORDER BY started_at DESC LIMIT 1").fetchone()
    if not r:
        return {"state": "SUCCEEDED", "job_id": None, "detail": "no refresh has run yet"}
    return {"state": r[1], "job_id": r[0], "started_at": r[2].isoformat(),
            "finished_at": r[3].isoformat() if r[3] else None, "detail": r[4]}

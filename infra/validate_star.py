"""Valida el SQL del ETL contra el oráculo del harness SIN pasar por Kinesis ni la EC2.

1. Escribe los eventos sucios del replay (mismo seed) en un objeto aparte de la landing zone.
2. Corre el mismo refresco que el backend (backend/app/star.py) desde este PC.
3. Compara Q1..Q8, duplicados y fechas con el oráculo.
4. Borra el objeto de prueba (--keep para dejarlo).

Uso: python infra/validate_star.py --bucket airline-p3-XXXX [--seed 190]
"""
import argparse
import gzip
import json
import os
import sys

import boto3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "harness", "parcial3-harness-estudiantes"))
from airline_data.events import StarTruth, encode  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--bucket", required=True)
ap.add_argument("--seed", type=int, default=190)
ap.add_argument("--keep", action="store_true")
a = ap.parse_args()

os.environ.update(BUCKET=a.bucket, ATHENA_DATABASE="airline_star", ATHENA_WORKGROUP="airline-p3")
sys.path.insert(0, os.path.join(ROOT, "backend"))
from app import star_sql  # noqa: E402
from app.star import run_sql  # noqa: E402  (pool is never opened here)

truth = StarTruth(a.seed, 20000, 0)
s3 = boto3.client("s3")
key = "raw/events/validation-replay.json.gz"
s3.put_object(Bucket=a.bucket, Key=key, Body=gzip.compress(b"\n".join(encode(e) for e in truth.arrivals)))
print(f"{len(truth.arrivals)} dirty events -> s3://{a.bucket}/{key}")

run = "validation"
fmt = {"bucket": a.bucket, "run": run}
for sql in star_sql.SOURCES:
    run_sql(sql.format(**fmt))
for table, ctas in star_sql.STAR:
    run_sql(f"DROP TABLE IF EXISTS {table}")
    # CTAS needs an empty location
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=a.bucket, Prefix=f"star/{table}/run={run}/"):
        objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if objs:
            s3.delete_objects(Bucket=a.bucket, Delete={"Objects": objs})
    r = run_sql(ctas.format(**fmt))
    print(f"{table}: {r['ms']} ms")


def q(sql):
    ath = boto3.client("athena")
    qid = run_sql(sql)["id"]
    rows = []
    for p in ath.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        rows += [[c.get("VarCharValue") for c in r["Data"]] for r in p["ResultSet"]["Rows"]]
    return rows[1:]


L = "LIKE 'rp-%'"
ok = True


def check(name, got, exp):
    global ok
    good = got == exp
    ok &= good
    print(f"{'OK ' if good else 'BAD'} {name}" + ("" if good else f"\n   got {str(got)[:300]}\n   exp {str(exp)[:300]}"))


rows = q(f"SELECT d.year, d.month, c.fare_class, SUM(f.revenue_cents) FROM fact_booking_event f JOIN dim_date d ON f.date_key=d.date_key "
         f"JOIN dim_fare_class c ON f.fare_class_key=c.fare_class_key WHERE f.event_id {L} GROUP BY 1,2,3")
check("Q1", {(int(r[0]), int(r[1]), r[2]): int(r[3]) for r in rows}, truth.q1())
rows = q(f"SELECT r.route, SUM(f.cancellations), SUM(f.bookings) FROM fact_booking_event f JOIN dim_route r ON f.route_key=r.route_key WHERE f.event_id {L} GROUP BY 1")
check("Q2", {r[0]: (int(r[1]), int(r[2])) for r in rows}, truth.q2())
rows = q(f"SELECT d.weekday_name, SUM(f.bookings) FROM fact_booking_event f JOIN dim_date d ON f.date_key=d.date_key WHERE f.event_id {L} GROUP BY 1")
check("Q3", {r[0]: int(r[1]) for r in rows}, truth.q3())
rows = q(f"SELECT r.route, SUM(f.revenue_cents) rev FROM fact_booking_event f JOIN dim_route r ON f.route_key=r.route_key WHERE f.event_id {L} GROUP BY 1 ORDER BY rev DESC, r.route LIMIT 10")
check("Q4", [(r[0], int(r[1])) for r in rows], truth.q4(10))
rows = q(f"SELECT r.route_category, d.year, d.month, SUM(f.revenue_cents) FROM fact_booking_event f JOIN dim_route r ON f.route_key=r.route_key "
         f"JOIN dim_date d ON f.date_key=d.date_key WHERE f.event_id {L} GROUP BY 1,2,3")
check("Q5", {(r[0], int(r[1]), int(r[2])): int(r[3]) for r in rows}, truth.q5())
s = {r[0]: int(r[1]) for r in q(f"SELECT r.route, COUNT(*) FROM fact_search f JOIN dim_route r ON f.route_key=r.route_key WHERE f.event_id {L} GROUP BY 1")}
b = {r[0]: int(r[1]) for r in q(f"SELECT r.route, SUM(f.bookings) FROM fact_booking_event f JOIN dim_route r ON f.route_key=r.route_key WHERE f.event_id {L} GROUP BY 1")}
check("Q6", {k: (s.get(k, 0), b.get(k, 0)) for k in truth.q6()}, truth.q6())
s = {r[0] == "true": int(r[1]) for r in q(f"SELECT d.is_holiday, COUNT(*) FROM fact_search f JOIN dim_date d ON f.date_key=d.date_key WHERE f.event_id {L} GROUP BY 1")}
b = {r[0] == "true": int(r[1]) for r in q(f"SELECT d.is_holiday, SUM(f.bookings) FROM fact_booking_event f JOIN dim_date d ON f.date_key=d.date_key WHERE f.event_id {L} GROUP BY 1")}
check("Q7", {k: (s.get(k, 0), b.get(k, 0)) for k in (False, True)}, truth.q7())
g = {r[0] == "true": int(r[1]) for r in q(f"SELECT d.is_long_weekend, SUM(f.bookings) FROM fact_booking_event f JOIN dim_date d ON f.date_key=d.date_key WHERE f.event_id {L} GROUP BY 1")}
check("Q8", {k: g.get(k, 0) for k in (False, True)}, truth.q8())
n = q(f"SELECT COUNT(*), COUNT(DISTINCT event_id) FROM fact_search WHERE event_id {L}")[0]
check("dedupe search", (int(n[0]), int(n[1])), (truth.n_search_unique,) * 2)
n = q(f"SELECT COUNT(*), COUNT(DISTINCT event_id) FROM fact_booking_event WHERE event_id {L}")[0]
check("dedupe booking", (int(n[0]), int(n[1])), (truth.n_booking_unique,) * 2)

if not a.keep:
    s3.delete_object(Bucket=a.bucket, Key=key)
    print("validation object deleted")
print("ALL OK" if ok else "SOME CHECKS FAILED")

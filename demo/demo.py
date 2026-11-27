"""Demo en vivo del parcial 3 para la sustentación (funciona igual en Windows, Linux y Mac).

Usa config.yaml y las credenciales del Learner Lab en ~/.aws/credentials. No necesita el AWS CLI.

  python demo/demo.py preparar   crea el stream de Kinesis y reinicia el consumidor (hacer primero)
  python demo/demo.py estado     cuenta, EC2, stream y /health
  python demo/demo.py vuelos     crea vuelos de muestra para el buscador web (http://<IP>:8000/)
  python demo/demo.py rapido     camino rápido: búsquedas, reserva, cancelación, eventos en Kinesis y /analytics/live
  python demo/demo.py s3         landing zone: el archivo que el consumidor escribió en S3
  python demo/demo.py estrella   camino analítico: refresh del ETL y consultas en Athena sobre la estrella
  python demo/demo.py apagar     borra el stream (deja de cobrar)
"""
import base64
import datetime as dt
import gzip
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request
import uuid

import boto3
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
API = CFG["backend"]["base_url"].rstrip("/")
AWS = CFG["aws"]
REGION, STREAM = AWS["region"], AWS["kinesis_stream"]
BUCKET, RAW_PREFIX = AWS["raw_events_uri"][5:].split("/", 1)
APP_TAG = "airline-p3"
STATE = pathlib.Path(__file__).resolve().parent / ".ultima_demo.json"

kin = boto3.client("kinesis", region_name=REGION)


def titulo(t):
    print(f"\n=== {t}")


def http(method, path, body=None, headers=None):
    req = urllib.request.Request(API + path, method=method, headers={"Content-Type": "application/json", **(headers or {})},
                                 data=json.dumps(body).encode() if body is not None else None)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            code, data = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, data = e.code, e.read()
    return code, json.loads(data or b"null"), time.perf_counter() - t0


def instance_id():
    ec2 = boto3.client("ec2", region_name=REGION)
    res = ec2.describe_instances(Filters=[{"Name": "tag:app", "Values": [APP_TAG]},
                                          {"Name": "instance-state-name", "Values": ["running"]}])
    inst = [i for r in res["Reservations"] for i in r["Instances"]]
    return inst[0]["InstanceId"] if inst else None


def ssm_run(iid, commands):
    ssm = boto3.client("ssm", region_name=REGION)
    cid = ssm.send_command(InstanceIds=[iid], DocumentName="AWS-RunShellScript",
                           Parameters={"commands": commands})["Command"]["CommandId"]
    for _ in range(60):
        time.sleep(2)
        try:
            out = ssm.get_command_invocation(CommandId=cid, InstanceId=iid)
        except ssm.exceptions.InvocationDoesNotExist:
            continue
        if out["Status"] not in ("Pending", "InProgress", "Delayed"):
            return out["Status"], out["StandardOutputContent"]
    return "Timeout", ""


def stream_exists():
    try:
        return kin.describe_stream_summary(StreamName=STREAM)["StreamDescriptionSummary"]
    except kin.exceptions.ResourceNotFoundException:
        return None


# ------------------------------------------------------------------------------------ comandos
def preparar():
    titulo("Stream de Kinesis")
    if stream_exists():
        print(f"{STREAM} ya existe")
    else:
        kin.create_stream(StreamName=STREAM, ShardCount=1, StreamModeDetails={"StreamMode": "PROVISIONED"})
        print("creando (1 shard aprovisionado, el mínimo que pide R11)...")
        kin.get_waiter("stream_exists").wait(StreamName=STREAM)
    s = stream_exists()
    print(f"estado={s['StreamStatus']} modo={s['StreamModeDetails']['StreamMode']} shards={s['OpenShardCount']} "
          f"retención={s['RetentionPeriodHours']} h")
    titulo("Consumidor en la EC2")
    iid = instance_id()
    if not iid:
        sys.exit("No hay EC2 corriendo con tag app=airline-p3: enciéndela en la consola de EC2.")
    # El checkpoint guardado es del stream anterior: se borra para leer el stream nuevo desde el principio.
    st, _ = ssm_run(iid, ['sudo -u postgres psql -d airline -c "TRUNCATE consumer_checkpoint"',
                          "systemctl restart airline-consumer", "sleep 3", "systemctl is-active airline-consumer"])
    print(f"checkpoint borrado y consumidor reiniciado en {iid}: {st}")
    estado()


def estado():
    titulo("Estado")
    print("cuenta AWS:", boto3.client("sts", region_name=REGION).get_caller_identity()["Account"])
    print("EC2:", instance_id() or "NO está corriendo")
    s = stream_exists()
    print("stream:", f"{STREAM} {s['StreamStatus']}" if s else "NO existe (python demo/demo.py preparar)")
    try:
        code, body, _ = http("GET", "/health")
        print("API /health:", code, body)
    except Exception as e:                                 # noqa: BLE001
        print("API /health: sin respuesta:", e)
    print("Swagger para probar a mano:", API + "/docs")


def rapido():
    if not stream_exists():
        sys.exit("Primero: python demo/demo.py preparar")
    fid = "DEMO-" + dt.datetime.now().strftime("%H%M%S")
    session = "demo-" + uuid.uuid4().hex[:6]
    titulo("0) Vista en vivo antes")
    print(http("GET", "/analytics/live?window=5")[1])

    titulo(f"1) Vuelo de prueba {fid} (ruta BAQ-CUC del seed)")
    print(http("POST", "/admin/flights", {"flight_id": fid, "route": "BAQ-CUC", "flight_date": "2026-12-15",
                                          "capacity": 5, "price_cents": 250000})[1])

    titulo("2) 4 búsquedas: la API responde sin esperar a Kinesis (R2)")
    for _ in range(4):
        code, body, t = http("GET", "/flights/search?origin=BAQ&destination=CUC&date=2026-12-15",
                             headers={"X-Session-Id": session})
        print(f"  {code} en {t:.3f} s -> {len(body)} vuelo(s)")

    titulo("3) Reserva BUSINESS (precio = base x factor)")
    code, res, _ = http("POST", "/reservations", {"flight_id": fid, "passenger_name": "Pasajero Demo",
                                                  "fare_class": "BUSINESS"})
    print(code, res)
    rid = res["reservation_id"]

    titulo("4) Cancelación, y cancelar otra vez (debe dar 409)")
    print(http("POST", f"/reservations/{rid}/cancel")[:2])
    print(http("POST", f"/reservations/{rid}/cancel")[:2])

    titulo("5) /analytics/live (cuenta por hora del evento, debe subir en segundos)")
    for i in range(10):
        time.sleep(1)
        live = http("GET", "/analytics/live?window=5")[1]
        if live["reservations"] and live["cancellations"]:
            break
    print(f"tras {i + 1} s:", live)

    titulo("6) Los eventos tal como están en Kinesis (sin nombre del pasajero)")
    shard = kin.list_shards(StreamName=STREAM)["Shards"][0]["ShardId"]
    it = kin.get_shard_iterator(StreamName=STREAM, ShardId=shard, ShardIteratorType="TRIM_HORIZON")["ShardIterator"]
    mine = []
    for _ in range(30):
        out = kin.get_records(ShardIterator=it, Limit=10000)
        for r in out["Records"]:
            e = json.loads(r["Data"])
            if e.get("session_id") == session or e.get("reservation_id") == rid:
                mine.append((r["PartitionKey"], e))
        it = out["NextShardIterator"]
        if out.get("MillisBehindLatest", 0) == 0:
            break
        time.sleep(0.2)
    for key, e in mine:
        print(f"  clave={key:<14} {e['event_type']:<22} {e['event_ts']}  id={e['event_id'][:8]}...")
    print("  ¿algún evento con passenger_name?", any("passenger_name" in e for _, e in mine))
    STATE.write_text(json.dumps({"reservation_id": rid, "flight_id": fid, "session": session,
                                 "t": dt.datetime.now(dt.timezone.utc).isoformat()}))
    print("\nEn ~1 minuto el consumidor los escribe en S3: python demo/demo.py s3")


def s3():
    s3c = boto3.client("s3", region_name=REGION)
    objs = s3c.list_objects_v2(Bucket=BUCKET, Prefix=RAW_PREFIX).get("Contents", [])
    while True:                                           # list_objects_v2 devuelve de a 1000
        if len(objs) % 1000:
            break
        more = s3c.list_objects_v2(Bucket=BUCKET, Prefix=RAW_PREFIX, StartAfter=objs[-1]["Key"]).get("Contents", [])
        if not more:
            break
        objs += more
    titulo(f"Landing zone s3://{BUCKET}/{RAW_PREFIX} ({len(objs)} archivos)")
    last = max(objs, key=lambda o: o["LastModified"])
    print("último:", last["Key"], last["LastModified"], f"{last['Size']} B")
    lines = gzip.decompress(s3c.get_object(Bucket=BUCKET, Key=last["Key"])["Body"].read()).decode().splitlines()
    print(f"{len(lines)} eventos (JSON por línea, gzip). Primeros:")
    for ln in lines[:5]:
        print(" ", ln[:150])


ATH_Q = {
    "La reserva de la demo dentro de la estrella (hecho + 3 dimensiones)": """
SELECT f.event_type, d.full_date, d.weekday_name, d.is_holiday, r.route, r.region, r.route_category,
       fc.fare_class, f.bookings, f.cancellations, f.revenue_cents
FROM fact_booking_event f
JOIN dim_date d ON f.date_key = d.date_key
JOIN dim_route r ON f.route_key = r.route_key
JOIN dim_fare_class fc ON f.fare_class_key = fc.fare_class_key
WHERE f.reservation_id = '{rid}' ORDER BY f.bookings DESC""",
    "Tamaño de cada tabla": """
SELECT 'fact_search' tabla, count(*) filas FROM fact_search UNION ALL
SELECT 'fact_booking_event', count(*) FROM fact_booking_event UNION ALL
SELECT 'dim_route', count(*) FROM dim_route UNION ALL
SELECT 'dim_fare_class', count(*) FROM dim_fare_class UNION ALL
SELECT 'dim_date', count(*) FROM dim_date""",
    "dim_date enriquecida: festivos y puentes de 2025": """
SELECT full_date, weekday_name, holiday_name, is_long_weekend FROM dim_date
WHERE is_holiday AND year = 2025 ORDER BY full_date LIMIT 6""",
    "SCD tipo 2: rutas que cambiaron de categoría": """
SELECT route, route_category, valid_from, valid_to, is_current FROM dim_route
WHERE route IN (SELECT route FROM dim_route GROUP BY route HAVING count(*) > 1)
ORDER BY route, valid_from LIMIT 6""",
    "Pregunta de negocio: ingreso neto por mes y categoría de ruta (eventos del replay)": """
SELECT substr(cast(f.date_key AS varchar), 1, 6) mes, r.route_category, sum(f.bookings) reservas,
       sum(f.cancellations) cancelaciones, sum(f.revenue_cents) / 100 ingreso_neto
FROM fact_booking_event f JOIN dim_route r ON f.route_key = r.route_key
WHERE f.event_id LIKE 'rp-%' GROUP BY 1, 2 ORDER BY 1, 2""",
    "Poda de particiones: un solo mes de fact_search (R10)": """
SELECT month, count(*) busquedas FROM fact_search WHERE month = '2025-02' GROUP BY month""",
}


def athena(sql):
    ath = boto3.client("athena", region_name=REGION)
    qid = ath.start_query_execution(QueryString=sql, WorkGroup=AWS["athena_workgroup"],
                                    QueryExecutionContext={"Database": AWS["athena_database"]})["QueryExecutionId"]
    while True:
        st = ath.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        if st["Status"]["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if st["Status"]["State"] != "SUCCEEDED":
        print("  ", st["Status"]["State"], st["Status"].get("StateChangeReason"))
        return
    for r in ath.get_query_results(QueryExecutionId=qid)["ResultSet"]["Rows"]:
        print("  " + " | ".join(c.get("VarCharValue", "") for c in r["Data"]))
    print(f"   (datos escaneados: {st['Statistics']['DataScannedInBytes'] / 1024:.0f} KB)")


def estrella():
    titulo("POST /admin/refresh-star (ETL con Athena CTAS desde la landing zone)")
    print(http("POST", "/admin/refresh-star")[1])
    t0 = time.time()
    while True:
        time.sleep(5)
        st = http("GET", "/admin/refresh-status")[1]
        if st["state"] != "RUNNING":
            break
        print(f"  RUNNING... {time.time() - t0:.0f} s")
    print(f"{st['state']} en {time.time() - t0:.0f} s")
    for part in (st.get("detail") or "").split("; "):
        print("  ", part)
    rid = json.loads(STATE.read_text())["reservation_id"] if STATE.exists() else "ninguna"
    for t, q in ATH_Q.items():
        titulo(t)
        athena(q.format(rid=rid))


def vuelos():
    """Vuelos de muestra para el buscador web: 4 rutas del seed, los próximos 7 días (repetirlo no duplica)."""
    rutas = ["BAQ-CUC", "MDE-CUC", "CUC-CTG", "LET-PSO"]
    hoy = dt.date.today()
    titulo("Vuelos de muestra para el buscador")
    nuevos = 0
    for ruta in rutas:
        for d in range(1, 8):
            fecha = hoy + dt.timedelta(days=d)
            fid = f"AV-{ruta.replace('-', '')}-{fecha:%m%d}"
            code, _, _ = http("POST", "/admin/flights", {"flight_id": fid, "route": ruta, "flight_date": fecha.isoformat(),
                                                         "capacity": 20, "price_cents": 180000 + 15000 * d})
            nuevos += code == 201
    print(f"{nuevos} vuelos nuevos. Rutas: {', '.join(rutas)}; fechas: {hoy + dt.timedelta(days=1)} a {hoy + dt.timedelta(days=7)}")
    print("Buscador:", API + "/")


def apagar():
    if stream_exists():
        kin.delete_stream(StreamName=STREAM, EnforceConsumerDeletion=True)
        print(f"stream {STREAM} borrado (deja de cobrar)")
    else:
        print("el stream ya no existe")


CMDS = {"preparar": preparar, "estado": estado, "vuelos": vuelos, "rapido": rapido, "s3": s3, "estrella": estrella, "apagar": apagar}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CMDS:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    CMDS[sys.argv[1]]()

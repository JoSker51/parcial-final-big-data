"""API del sistema de reservas · parcial 3.

Del parcial 2 se conservan: POST /admin/flights, GET /flights/search, POST /reservations,
GET /reservations/{id}, GET /health. Nuevos: cancelación, vista en vivo y refresco del esquema estrella.
"""
import datetime as dt
import logging
import os
import uuid
from contextlib import asynccontextmanager
from typing import Literal, Optional

import psycopg
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import star
from .db import init_schema, pool
from .publisher import new_event, publisher

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
SCHEMA = os.path.join(os.path.dirname(__file__), "..", "sql", "schema.sql")
CODE = r"^[A-Z]{3}$"
BUSINESS_FACTOR = 2.2          # precio BUSINESS = 2,2 × tarifa base del vuelo


@asynccontextmanager
async def lifespan(app):
    pool.open(wait=True)
    with pool.connection() as c:                       # several workers start at once: serialize DDL
        c.execute("SELECT pg_advisory_xact_lock(4242)")
        with open(SCHEMA, encoding="utf-8") as fh:
            c.execute(fh.read())
    publisher.start()
    yield
    publisher.stop()
    pool.close()


app = FastAPI(title="Airline reservations · parcial 3", lifespan=lifespan)


# ------------------------------------------------------------------------------------- models
class FlightIn(BaseModel):
    flight_id: str = Field(min_length=1, max_length=64)
    route: str = Field(pattern=r"^[A-Z]{3}-[A-Z]{3}$")
    flight_date: dt.date
    capacity: int = Field(gt=0)
    price_cents: int = Field(gt=0)


class ReservationIn(BaseModel):
    flight_id: str
    passenger_name: str = Field(min_length=1, max_length=200)
    fare_class: Literal["ECONOMY", "BUSINESS"] = "ECONOMY"


def reservation_out(r) -> dict:
    return {"reservation_id": r[0], "flight_id": r[1], "status": r[2], "passenger_name": r[3],
            "fare_class": r[4], "price_cents": r[5]}


# ---------------------------------------------------------------------------------- endpoints
@app.get("/", include_in_schema=False)
def customer_page():
    """Buscador web (heredado del parcial 2, con cancelación, vista en vivo y refresco de la estrella)."""
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))


@app.get("/health")
def health():
    with pool.connection() as c:
        c.execute("SELECT 1")
    return {"status": "ok", "publisher": publisher.stats, "queue": publisher.q.qsize()}


@app.post("/admin/flights", status_code=201)
def create_flight(f: FlightIn):
    o, d = f.route.split("-")
    try:
        with pool.connection() as c:
            c.execute("INSERT INTO flight (flight_id, route, origin, destination, flight_date, capacity, price_cents) "
                      "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                      (f.flight_id, f.route, o, d, f.flight_date, f.capacity, f.price_cents))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "flight_id already exists")
    return f.model_dump(mode="json")


@app.get("/flights/search")
def search(origin: str = Query(pattern=CODE), destination: str = Query(pattern=CODE), date: dt.date = Query(),
           x_session_id: Optional[str] = Header(default=None)):
    with pool.connection() as c:
        rows = c.execute(
            "SELECT flight_id, route, flight_date, capacity - seats_sold, price_cents FROM flight "
            "WHERE origin = %s AND destination = %s AND flight_date = %s AND seats_sold < capacity "
            "ORDER BY flight_id", (origin, destination, date)).fetchall()
    out = [{"flight_id": r[0], "route": r[1], "flight_date": r[2].isoformat(), "seats_available": r[3],
            "price_cents": r[4]} for r in rows]
    # Fire-and-forget: the response does not wait for Kinesis (R2).
    publisher.publish(new_event("search_performed", session_id=x_session_id or f"anon-{uuid.uuid4().hex}",
                                origin=origin, destination=destination, travel_date=date.isoformat(),
                                results_count=len(out)))
    return out


@app.post("/reservations", status_code=201)
def reserve(r: ReservationIn):
    rid = "R" + uuid.uuid4().hex[:12].upper()
    try:
        with pool.connection() as c, c.transaction():
            c.execute("SET LOCAL lock_timeout = '10s'")
            f = c.execute("SELECT capacity, seats_sold, price_cents, route, flight_date FROM flight "
                          "WHERE flight_id = %s FOR UPDATE", (r.flight_id,)).fetchone()
            if f is None:
                raise HTTPException(404, "unknown flight")
            if f[1] >= f[0]:
                raise HTTPException(409, "no seats left")
            price = int(round(f[2] * (BUSINESS_FACTOR if r.fare_class == "BUSINESS" else 1.0)))
            c.execute("UPDATE flight SET seats_sold = seats_sold + 1 WHERE flight_id = %s", (r.flight_id,))
            c.execute("INSERT INTO reservation (reservation_id, flight_id, passenger_name, fare_class, price_cents, status) "
                      "VALUES (%s,%s,%s,%s,%s,'CONFIRMED')", (rid, r.flight_id, r.passenger_name, r.fare_class, price))
    except psycopg.errors.LockNotAvailable:
        raise HTTPException(409, "flight busy, try again")
    # Published AFTER the commit: an event never describes a reservation that does not exist.
    publisher.publish(new_event("reservation_created", reservation_id=rid, flight_id=r.flight_id, route=f[3],
                                flight_date=f[4].isoformat(), fare_class=r.fare_class, price_cents=price))
    return {"reservation_id": rid, "flight_id": r.flight_id, "status": "CONFIRMED",
            "passenger_name": r.passenger_name, "fare_class": r.fare_class, "price_cents": price}


@app.get("/reservations/{rid}")
def get_reservation(rid: str):
    with pool.connection() as c:
        r = c.execute("SELECT reservation_id, flight_id, status, passenger_name, fare_class, price_cents "
                      "FROM reservation WHERE reservation_id = %s", (rid,)).fetchone()
    if r is None:
        raise HTTPException(404, "unknown reservation")
    return reservation_out(r)


@app.post("/reservations/{rid}/cancel")
def cancel(rid: str):
    with pool.connection() as c, c.transaction():
        r = c.execute("SELECT r.reservation_id, r.flight_id, r.status, r.passenger_name, r.fare_class, r.price_cents, "
                      "f.route, f.flight_date FROM reservation r JOIN flight f USING (flight_id) "
                      "WHERE r.reservation_id = %s FOR UPDATE", (rid,)).fetchone()
        if r is None:
            raise HTTPException(404, "unknown reservation")
        if r[2] == "CANCELLED":
            raise HTTPException(409, "already cancelled")
        c.execute("UPDATE reservation SET status = 'CANCELLED', cancelled_at = now() WHERE reservation_id = %s", (rid,))
        c.execute("UPDATE flight SET seats_sold = seats_sold - 1 WHERE flight_id = %s", (r[1],))
    publisher.publish(new_event("reservation_cancelled", reservation_id=rid, flight_id=r[1], route=r[6],
                                flight_date=r[7].isoformat(), fare_class=r[4], price_cents=r[5]))
    return reservation_out((r[0], r[1], "CANCELLED", r[3], r[4], r[5]))


@app.get("/analytics/live")
def live(window: int = Query(5, ge=1, le=60)):
    """Fast path: counts what the stream consumer wrote, by EVENT time. Never touches Athena."""
    with pool.connection() as c:
        rows = c.execute("SELECT event_type, count(*) FROM live_event "
                         "WHERE event_ts > now() - make_interval(mins => %s) AND event_ts <= now() + interval '5 seconds' "
                         "GROUP BY 1", (window,)).fetchall()
    n = dict(rows)
    s, b, x = n.get("search_performed", 0), n.get("reservation_created", 0), n.get("reservation_cancelled", 0)
    return {"window_minutes": window, "searches": s, "reservations": b, "cancellations": x,
            "conversion": round(b / s, 6) if s else 0.0}


@app.post("/admin/refresh-star", status_code=202)
def refresh_star(if_new: bool = False):
    run_id, started = star.start_refresh(only_if_new=if_new)
    return JSONResponse({"job_id": run_id, "started": started}, status_code=202)


@app.get("/admin/refresh-status")
def refresh_status():
    return star.status()

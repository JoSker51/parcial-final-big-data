-- Parcial 3 · base transaccional (PostgreSQL local en la EC2).
-- Las tablas flight y reservation vienen del parcial 2; live_event, consumer_checkpoint y etl_run son nuevas.

CREATE TABLE IF NOT EXISTS flight (
    flight_id    text PRIMARY KEY,
    route        text    NOT NULL,
    origin       text    NOT NULL,
    destination  text    NOT NULL,
    flight_date  date    NOT NULL,
    capacity     integer NOT NULL CHECK (capacity > 0),
    seats_sold   integer NOT NULL DEFAULT 0,
    price_cents  integer NOT NULL CHECK (price_cents > 0),
    CONSTRAINT ck_no_oversell CHECK (seats_sold BETWEEN 0 AND capacity)
);
CREATE INDEX IF NOT EXISTS ix_flight_search ON flight (origin, destination, flight_date);

CREATE TABLE IF NOT EXISTS reservation (
    reservation_id text PRIMARY KEY,
    flight_id      text NOT NULL REFERENCES flight (flight_id),
    passenger_name text NOT NULL,
    fare_class     text NOT NULL CHECK (fare_class IN ('ECONOMY', 'BUSINESS')),
    price_cents    integer NOT NULL,
    status         text NOT NULL CHECK (status IN ('CONFIRMED', 'CANCELLED')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    cancelled_at   timestamptz
);

-- Estado del camino rápido: lo escribe SOLO el consumidor del stream (consumer/consumer.py).
-- Guarda los eventos recientes (por event_ts) y el PK en event_id deduplica las reentregas.
CREATE TABLE IF NOT EXISTS live_event (
    event_id   text PRIMARY KEY,
    event_type text        NOT NULL,
    event_ts   timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_live_event_ts ON live_event (event_ts);

-- Último número de secuencia de Kinesis que ya quedó escrito en S3 (por shard).
CREATE TABLE IF NOT EXISTS consumer_checkpoint (
    shard_id        text PRIMARY KEY,
    sequence_number text NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now()
);

-- Corridas del ETL del esquema estrella (POST /admin/refresh-star).
CREATE TABLE IF NOT EXISTS etl_run (
    run_id      text PRIMARY KEY,
    state       text NOT NULL CHECK (state IN ('RUNNING', 'SUCCEEDED', 'FAILED')),
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    detail      text
);

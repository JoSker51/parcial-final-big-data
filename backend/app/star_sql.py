"""SQL (Athena / Trino) del ETL landing zone -> esquema estrella.

Cada refresco reconstruye las 5 tablas con CTAS en una carpeta nueva `run=<id>/` y luego borra las
carpetas viejas. Reconstruir completo es idempotente por construcción: correr dos veces el mismo
lote produce exactamente las mismas filas (no hay INSERT que pueda duplicar).

Marcadores: {bucket}, {run}.
"""

# ------------------------------------------------------------------ fuentes (CREATE ... IF NOT EXISTS)
SOURCES = [
    # Landing zone: JSON por líneas (gzip) que escribe el consumidor. Acepta columnas faltantes.
    """CREATE EXTERNAL TABLE IF NOT EXISTS raw_events (
        event_id string, event_type string, event_ts string, schema_version int,
        session_id string, origin string, destination string, travel_date string, results_count int,
        reservation_id string, flight_id string, route string, flight_date string,
        fare_class string, price_cents bigint)
    ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
    WITH SERDEPROPERTIES ('ignore.malformed.json' = 'true')
    LOCATION 's3://{bucket}/raw/events/'""",

    """CREATE EXTERNAL TABLE IF NOT EXISTS ref_routes (route string, origin string, destination string, region string)
    ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
    LOCATION 's3://{bucket}/ref/routes/' TBLPROPERTIES ('skip.header.line.count' = '1')""",

    """CREATE EXTERNAL TABLE IF NOT EXISTS ref_route_category_history (route string, route_category string, effective_date string)
    ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
    LOCATION 's3://{bucket}/ref/route_category_history/' TBLPROPERTIES ('skip.header.line.count' = '1')""",

    """CREATE EXTERNAL TABLE IF NOT EXISTS ref_holidays (holiday_date string, holiday_name string)
    ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
    LOCATION 's3://{bucket}/ref/holidays/' TBLPROPERTIES ('skip.header.line.count' = '1')""",
]

PARQUET = "format = 'PARQUET', write_compression = 'SNAPPY', external_location = 's3://{bucket}/star/%s/run={run}/'"

# ------------------------------------------------------------------ dimensiones
DIM_DATE = """CREATE TABLE dim_date WITH (""" + PARQUET % "dim_date" + """) AS
WITH days AS (
    SELECT date_add('day', n, DATE '2023-01-01') AS d
    FROM UNNEST(sequence(0, date_diff('day', DATE '2023-01-01', DATE '2027-12-31'))) AS t(n)
), hol AS (
    SELECT CAST(trim(holiday_date) AS DATE) AS hd, max(trim(holiday_name)) AS holiday_name
    FROM ref_holidays GROUP BY 1
), hs AS (
    SELECT array_agg(hd) AS arr FROM hol
)
SELECT
    CAST(year(d) * 10000 + month(d) * 100 + day(d) AS INTEGER)                       AS date_key,
    d                                                                              AS full_date,
    CAST(year(d) AS INTEGER)                                                       AS year,
    CAST(quarter(d) AS INTEGER)                                                    AS quarter,
    CAST(month(d) AS INTEGER)                                                      AS month,
    element_at(ARRAY['January','February','March','April','May','June','July','August',
                     'September','October','November','December'], month(d))      AS month_name,
    substr(CAST(d AS VARCHAR), 1, 7)                                               AS year_month,
    CAST(day(d) AS INTEGER)                                                        AS day_of_month,
    CAST(day_of_week(d) AS INTEGER)                                                AS weekday,
    element_at(ARRAY['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'],
               day_of_week(d))                                                     AS weekday_name,
    day_of_week(d) >= 6                                                            AS is_weekend,
    h.hd IS NOT NULL                                                               AS is_holiday,
    COALESCE(h.holiday_name, '')                                                   AS holiday_name,
    CASE day_of_week(d)
        WHEN 1 THEN contains(hs.arr, d)                                            -- holiday Monday
        WHEN 5 THEN contains(hs.arr, d)                                            -- holiday Friday
        WHEN 6 THEN contains(hs.arr, date_add('day', -1, d)) OR contains(hs.arr, date_add('day', 2, d))
        WHEN 7 THEN contains(hs.arr, date_add('day', -2, d)) OR contains(hs.arr, date_add('day', 1, d))
        ELSE false
    END                                                                            AS is_long_weekend
FROM days
CROSS JOIN hs
LEFT JOIN hol h ON h.hd = days.d"""

# Tipo 2: una fila por versión. valid_to = inicio de la versión siguiente (exclusivo) o 9999-12-31.
DIM_ROUTE = """CREATE TABLE dim_route WITH (""" + PARQUET % "dim_route" + """) AS
WITH h AS (
    SELECT trim(route) AS route, trim(route_category) AS route_category, CAST(trim(effective_date) AS DATE) AS vf
    FROM ref_route_category_history
), v AS (
    SELECT h.route, r.origin, r.destination, r.region, h.route_category, h.vf AS valid_from,
           COALESCE(lead(h.vf) OVER (PARTITION BY h.route ORDER BY h.vf), DATE '9999-12-31') AS valid_to,
           row_number() OVER (PARTITION BY h.route ORDER BY h.vf) AS version
    FROM h JOIN (SELECT trim(route) AS route, trim(origin) AS origin, trim(destination) AS destination,
                        trim(region) AS region FROM ref_routes) r ON r.route = h.route
)
SELECT CAST(row_number() OVER (ORDER BY route, valid_from) AS INTEGER) AS route_key,
       route, origin, destination, region, route_category, valid_from, valid_to,
       valid_to = DATE '9999-12-31' AS is_current,
       CAST(version AS INTEGER) AS version
FROM v
UNION ALL   -- miembro "desconocido": búsquedas a rutas que no están en la referencia
SELECT 0, 'UNKNOWN', 'UNK', 'UNK', 'UNKNOWN', 'UNKNOWN', DATE '1900-01-01', DATE '9999-12-31', true, 1"""

DIM_FARE_CLASS = """CREATE TABLE dim_fare_class WITH (""" + PARQUET % "dim_fare_class" + """) AS
SELECT CAST(k AS INTEGER) AS fare_class_key, fc AS fare_class, premium AS is_premium
FROM (VALUES (0, 'UNKNOWN', false), (1, 'ECONOMY', false), (2, 'BUSINESS', true)) AS t(k, fc, premium)"""

# ------------------------------------------------------------------ hechos
# Dedupe por event_id (row_number), fecha por event_ts, as-of join con la versión vigente de la ruta.
FACT_SEARCH = """CREATE TABLE fact_search WITH (""" + PARQUET % "fact_search" + """, partitioned_by = ARRAY['month']) AS
WITH e AS (
    SELECT *, row_number() OVER (PARTITION BY event_id ORDER BY event_ts) AS rn
    FROM raw_events
    WHERE event_type = 'search_performed' AND event_id IS NOT NULL AND event_ts IS NOT NULL
), c AS (
    SELECT event_id, event_ts, CAST(substr(event_ts, 1, 10) AS DATE) AS d,
           origin || '-' || destination AS route, travel_date, results_count
    FROM e WHERE rn = 1
)
SELECT c.event_id,
       CAST(year(c.d) * 10000 + month(c.d) * 100 + day(c.d) AS INTEGER)       AS date_key,
       COALESCE(r.route_key, 0)                                            AS route_key,
       CAST(COALESCE(c.results_count, 0) AS INTEGER)                       AS results_count,
       CAST(1 AS INTEGER)                                                  AS searches,
       CAST(replace(replace(c.event_ts, 'T', ' '), 'Z', '') AS TIMESTAMP)  AS event_ts,
       TRY_CAST(c.travel_date AS DATE)                                     AS travel_date,
       CAST(date_diff('day', c.d, TRY_CAST(c.travel_date AS DATE)) AS INTEGER) AS days_to_travel,
       substr(c.event_ts, 1, 7)                                            AS month
FROM c
LEFT JOIN dim_route r ON r.route = c.route AND c.d >= r.valid_from AND c.d < r.valid_to"""

FACT_BOOKING = """CREATE TABLE fact_booking_event WITH (""" + PARQUET % "fact_booking_event" + """) AS
WITH e AS (
    SELECT *, row_number() OVER (PARTITION BY event_id ORDER BY event_ts) AS rn
    FROM raw_events
    WHERE event_type IN ('reservation_created', 'reservation_cancelled')
      AND event_id IS NOT NULL AND event_ts IS NOT NULL
), c AS (
    SELECT *, CAST(substr(event_ts, 1, 10) AS DATE) AS d,
           CASE WHEN event_type = 'reservation_created' THEN 1 ELSE -1 END AS sign
    FROM e WHERE rn = 1
)
SELECT c.event_id,
       CAST(year(c.d) * 10000 + month(c.d) * 100 + day(c.d) AS INTEGER)       AS date_key,
       COALESCE(r.route_key, 0)                                            AS route_key,
       COALESCE(f.fare_class_key, 0)                                       AS fare_class_key,
       c.reservation_id,
       c.event_type,
       CAST(IF(c.sign = 1, 1, 0) AS INTEGER)                                AS bookings,
       CAST(IF(c.sign = -1, 1, 0) AS INTEGER)                               AS cancellations,
       CAST(c.sign * c.price_cents AS BIGINT)                              AS revenue_cents,
       c.flight_id,
       TRY_CAST(c.flight_date AS DATE)                                     AS flight_date,
       CAST(c.price_cents AS BIGINT)                                       AS price_cents,
       CAST(replace(replace(c.event_ts, 'T', ' '), 'Z', '') AS TIMESTAMP)  AS event_ts
FROM c
LEFT JOIN dim_route r      ON r.route = c.route AND c.d >= r.valid_from AND c.d < r.valid_to
LEFT JOIN dim_fare_class f ON f.fare_class = c.fare_class"""

# Orden: las dimensiones antes que los hechos (los hechos las usan para resolver claves).
STAR = [("dim_date", DIM_DATE), ("dim_route", DIM_ROUTE), ("dim_fare_class", DIM_FARE_CLASS),
        ("fact_search", FACT_SEARCH), ("fact_booking_event", FACT_BOOKING)]

# Guía de la demo en vivo — Parcial 3

Cómo mostrarle al profesor que el sistema funciona, paso a paso, sin ayuda externa.
Todo se corre desde la carpeta del proyecto con el Python del venv (`C:\Users\santi\venvs\bigdata\Scripts\python.exe`, aquí abreviado `python`).

## 1. Antes de entrar (10 minutos antes)

1. Abrir el Learner Lab y pulsar **Start Lab**. Esperar a que el círculo esté en verde.
2. En **AWS Details → Show**, copiar el bloque de credenciales y pegarlo en `C:\Users\santi\.aws\credentials`, reemplazando las anteriores, y guardar.
3. En la consola de EC2, comprobar que `airline-p3-backend` está *running*. Si está detenida, encenderla: la IP elástica 100.57.230.108 no cambia.
4. Preparar el sistema:

```
python demo/demo.py preparar
```

Esto crea el stream de Kinesis (1 shard), borra el checkpoint del stream anterior y reinicia el consumidor. Al final debe mostrar `stream: airline-events ACTIVE` y `API /health: 200`.

5. Crear vuelos de muestra para el buscador (4 rutas del seed, los próximos 7 días; repetirlo no duplica):

```
python demo/demo.py vuelos
```

> Durante la calificación conviene detener el refresco automático, para que no reconstruya la estrella mientras el harness consulta:
> en la consola de EC2 → Connect → Session Manager: `sudo systemctl stop airline-star-refresh.timer` (al terminar: `start`).

## Demo con el buscador web (lo que pide el profesor)

Abrir **http://100.57.230.108:8000/** en el navegador. Rutas con vuelos: BAQ-CUC, MDE-CUC, CUC-CTG, LET-PSO (fechas: mañana y los 6 días siguientes).

| Paso | Dónde | Qué hacer | Qué se ve |
|---|---|---|---|
| 1 | Buscador | Buscar BAQ → CUC con la fecha de mañana, reservar y luego cancelar en "Mis reservas" | El panel **En vivo** sube en 1–2 s: búsquedas, reservas, cancelaciones y conversión (camino rápido, R3) |
| 2 | Consola AWS → **Kinesis** → airline-events → **Data viewer** (shard 0, Trim horizon) | Ver los registros | Los eventos JSON de esos clics, sin nombre del pasajero (R1) |
| 3 | Consola AWS → **S3** → airline-p3-922632865072 → **raw/events/** | Esperar ~1 min y ordenar por fecha | Un archivo `.json.gz` nuevo con los eventos (landing zone, R4) |
| 4 | Buscador → **Reconstruir estrella** | Pulsar y esperar ~20 s | SUCCEEDED y el tiempo de cada tabla (ETL con Athena CTAS, R8) |
| 5 | Consola AWS → **Athena** (workgroup airline-p3, base airline_star) | Ejecutar la consulta de abajo con el código de la reserva | La reserva en `fact_booking_event` (+precio al crear, −precio al cancelar) unida a fecha, ruta y clase |
| 6 | Consola AWS → **S3** → **star/** | Abrir `fact_search/run=…/` | La estrella en Parquet, particionada por `month=` (R5, R10) |

Consulta para el paso 5 (cambiar el código por el de "Mis reservas"):

```
SELECT f.event_type, d.full_date, d.weekday_name, r.route, r.route_category, fc.fare_class, f.bookings, f.cancellations, f.revenue_cents FROM fact_booking_event f JOIN dim_date d ON f.date_key = d.date_key JOIN dim_route r ON f.route_key = r.route_key JOIN dim_fare_class fc ON f.fare_class_key = fc.fare_class_key WHERE f.reservation_id = 'RXXXXXXXXXXXX';
```

En **Athena → Recent queries** se ven los `DROP TABLE` y `CREATE TABLE AS SELECT` que lanzó el botón: ese es el ETL.

## 2. La demo por terminal (alternativa)

| Paso | Comando | Qué se ve | Requisito | Qué decir |
|---|---|---|---|---|
| 1 | `python demo/demo.py estado` | Cuenta, EC2, stream activo, /health | — | "Este es el despliegue en mi cuenta del Learner Lab." |
| 2 | `python demo/demo.py rapido` | 4 búsquedas en ~0,2 s, reserva BUSINESS, cancelación, segundo cancel = 409, `/analytics/live` sube en 1–2 s, los 6 eventos en Kinesis | R1, R2, R3 | "La API publica el evento sin esperar a Kinesis; el consumidor lo pone en PostgreSQL y la vista en vivo lo cuenta por la hora del evento. Las búsquedas usan session_id como clave; las reservas, flight_id. Ningún evento lleva el nombre del pasajero." |
| 3 | esperar ~1 minuto, luego `python demo/demo.py s3` | El archivo JSON-gzip que escribió el consumidor con esos eventos | R4 | "El mismo consumidor guarda los eventos crudos en la landing zone cada 60 s; el requisito pide menos de 5 min." |
| 4 | `python demo/demo.py estrella` | El ETL termina en ~20 s; la reserva demo aparece en `fact_booking_event` (+precio al crear, −precio al cancelar) unida a las 3 dimensiones; festivos; SCD2; ingresos por mes y categoría; poda de particiones | R5–R10 | "El ETL lee la landing zone, deduplica por event_id, usa la fecha del evento y asigna la versión de la ruta vigente ese día. La estrella es Parquet y la tabla de búsquedas está particionada por mes, por eso Athena escanea pocos KB." |
| 5 | (opcional) navegador en `http://100.57.230.108:8000/docs` | Swagger: probar cualquier endpoint a mano | — | Útil si el profesor pide una búsqueda o una reserva concreta. |
| 6 | Correr el harness (sección 3) | 70/70 | R1–R12 | — |
| 7 | `python demo/demo.py apagar` | Stream borrado | R11 | "El stream cobra por hora; solo existe mientras se prueba." |

Si el profesor quiere ver la consola de AWS: **Kinesis → Data streams → airline-events → Monitoring** (gráficas de registros entrantes), **S3 → airline-p3-922632865072 → raw/events/** (landing zone) y **star/** (Parquet), **Athena → workgroup airline-p3 → base airline_star** (las mismas consultas).

## 3. Correr el harness

```
cd harness/parcial3-harness-estudiantes
python -m pytest -q
```

Tarda unos 3 minutos, inyecta unos 20 000 eventos en el stream y deja el resultado en `report.md`. El profesor usa el mismo harness con otros datos.

## 4. Si algo falla

| Síntoma | Causa | Arreglo |
|---|---|---|
| `ExpiredToken` o `InvalidClientTokenId` | Credenciales de una sesión anterior del lab | Volver a copiar las credenciales (paso 1.2) |
| `/health` sin respuesta | EC2 detenida | Encenderla en la consola de EC2 y esperar 1–2 min |
| El buscador no encuentra vuelos | No hay vuelos para esa ruta y fecha | `python demo/demo.py vuelos` y buscar una ruta y fecha de las que imprime |
| `rapido` dice que primero hay que preparar | El stream no existe | `python demo/demo.py preparar` |
| `/analytics/live` no sube | Consumidor con el checkpoint de un stream borrado | `python demo/demo.py preparar` (lo reinicia) |
| `s3` no muestra los eventos nuevos | Aún no pasó el minuto de flush | Esperar 60 s y repetir |
| La reserva sale con ruta `UNKNOWN` | Se usó una ruta que no está en `ref/routes_ref.csv` | Normal: es el miembro "desconocido" de la dimensión; la demo usa BAQ-CUC, que sí está |

# Parcial 3 — Eventos con Kinesis, vista en vivo y esquema estrella

Big Data e Ingeniería de Datos · 2026-2 · Seed del equipo **190**
Integrantes: Luis Alejandro Caro Díaz · José Santiago Gonzales Enriquez

Resultado del harness: **70/70** ([report.md](report.md)). Documento de entrega: [docs/PARCIAL3-DOCUMENTO.pdf](docs/PARCIAL3-DOCUMENTO.pdf)
(fuente LaTeX en [docs/latex/](docs/latex/), versión Word en [docs/PARCIAL3-DOCUMENTO.docx](docs/PARCIAL3-DOCUMENTO.docx)).

![Arquitectura](docs/img/arquitectura.png)

## Dos caminos

- **Rápido (segundos):** la API publica cada búsqueda, reserva y cancelación en Kinesis. Un consumidor guarda los
  eventos de la última hora en PostgreSQL y `GET /analytics/live` los cuenta por hora del evento.
- **Analítico (minutos):** el mismo consumidor escribe los eventos crudos en S3 (landing zone). Un ETL con Athena CTAS
  deduplica, asigna la fecha del evento y la versión SCD2 de la ruta, y reconstruye el esquema estrella en Parquet.

## Demo en vivo

Guía paso a paso: [docs/GUIA-DEMO.pdf](docs/GUIA-DEMO.pdf) (fuente LaTeX en docs/latex/GUIA-DEMO.tex).

**Buscador web:** `http://<IP de la EC2>:8000/` permite buscar, reservar y cancelar, muestra los contadores de
`/analytics/live` cada 2 s y tiene un botón para reconstruir la estrella. Los vuelos de muestra se crean con
`python demo/demo.py vuelos`.

Por terminal:

```bash
python demo/demo.py preparar   # crea el stream y reinicia el consumidor
python demo/demo.py rapido     # búsquedas, reserva, cancelación, eventos en Kinesis, /analytics/live
python demo/demo.py s3         # (1 min después) los eventos en la landing zone
python demo/demo.py estrella   # refresh del ETL y consultas en Athena sobre la estrella
python demo/demo.py apagar     # borra el stream
```

## Estructura

| Ruta | Contenido |
|---|---|
| `backend/app/main.py` | API: búsqueda, reservas, cancelación, vista en vivo y refresco de la estrella |
| `backend/app/publisher.py` | Publicación asíncrona a Kinesis con reintentos |
| `backend/app/star_sql.py`, `star.py` | Job de carga: SQL del ETL (CTAS) y su orquestador |
| `backend/sql/schema.sql` | Tablas de PostgreSQL |
| `consumer/consumer.py` | Consumidor del stream: vista en vivo + landing zone en S3 |
| `infra/01_bucket_athena.sh` | Bucket, datos de referencia del seed, base de Glue y workgroup de Athena (límite 1 GB) |
| `infra/stream_create.sh`, `stream_delete.sh` | Crear y borrar el stream de Kinesis |
| `infra/03_ec2.sh`, `04_redeploy.sh`, `ec2_install.sh` | EC2 con la API, el consumidor y el refresco cada 10 min |
| `config.yaml` | Configuración del harness (sin credenciales) |
| `cost_projection.yaml` | Proyección mensual de costos |

## Despliegue (Git Bash, credenciales del Learner Lab en `~/.aws/credentials`)

```bash
bash infra/01_bucket_athena.sh
bash infra/03_ec2.sh
bash infra/stream_create.sh      # el stream cobra por hora: crearlo solo al probar
# pytest en la carpeta del harness del docente, con este config.yaml y cost_projection.yaml
bash infra/stream_delete.sh
```

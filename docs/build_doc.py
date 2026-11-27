"""Genera docs/PARCIAL3-DOCUMENTO.docx (python-docx). Lee el resultado del harness de report.json."""
import json
import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPORT = os.path.join(ROOT, "report.json")
rep = json.load(open(REPORT, encoding="utf-8")) if os.path.exists(REPORT) else None

doc = Document()
sec = doc.sections[0]
sec.left_margin = sec.right_margin = Cm(2.2)
sec.top_margin = sec.bottom_margin = Cm(2.0)
st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(10.5)
for name, size in (("Heading 1", 15), ("Heading 2", 12.5), ("Heading 3", 11)):
    s = doc.styles[name]
    s.font.name = "Calibri"
    s.font.size = Pt(size)
    s.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)


def shade(cell, hex_):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), hex_)
    tcPr.append(sh)


def table(header, rows, widths=None, size=9):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(str(h))
        r.bold = True
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        shade(c, "1F3A5F")
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            txt = str(v)
            bold = txt.startswith("**")
            r = p.add_run(txt.strip("*"))
            r.bold = bold
            r.font.size = Pt(size)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    doc.add_paragraph()
    return t


def P(text, bold_lead=None, italic=False):
    p = doc.add_paragraph()
    if bold_lead:
        p.add_run(bold_lead + " ").bold = True
    r = p.add_run(text)
    r.italic = italic
    return p


def B(text, lead=None):
    p = doc.add_paragraph(style="List Bullet")
    if lead:
        p.add_run(lead + " ").bold = True
    p.add_run(text)
    return p


def H(text, level=1):
    doc.add_heading(text, level=level)


def fig(path, caption, width=16.5):
    doc.add_picture(path, width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph()
    r = p.add_run(caption)
    r.italic = True
    r.font.size = Pt(9)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


# ======================================================================================= portada
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("TERCER PARCIAL")
r.bold = True
r.font.size = Pt(20)
for line, size in (("Sistema de reservas de aerolínea", 15),
                   ("Eventos con Kinesis, vista en vivo y esquema estrella en Athena", 12.5),
                   ("Big Data e Ingeniería de Datos · 2026-2", 11)):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(line).font.size = Pt(size)
doc.add_paragraph()
for line in ("Integrantes: Luis Alejandro Caro Díaz · José Santiago Gonzales Enriquez",
             "Docente: Camilo Enrique Rodríguez Torres",
             "Seed del equipo: 190 · AWS Academy Learner Lab (cuenta 922632865072), región us-east-1",
             "Repositorio: https://github.com/JoSker51/parcial-final-big-data"):
    p = doc.add_paragraph(line)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

if rep:
    score = f"{rep['points']:g} / {rep['max_points']:g}"
    passed = sum(1 for r in rep["requirements"].values() if r["status"] == "passed") if isinstance(rep.get("requirements"), dict) else None
else:
    score, passed = "pendiente", None
table(["Resultado del harness", "Costo mensual proyectado", "Límite R12"],
      [[score, "US$ 21,03", "US$ 50 (mín. entre 1,5 × 60 y el presupuesto)"]], [5.5, 5.5, 5.5], 10)

# ======================================================================================= 1
H("1. Resumen")
P("En el segundo parcial el sistema analizaba el histórico por lotes. En este parcial también reacciona a lo que "
  "pasa en el momento: cada búsqueda, reserva y cancelación publica un evento en Amazon Kinesis. De ahí salen dos "
  "caminos con latencias y estructuras distintas:")
B("un consumidor lee el stream y mantiene los eventos de la última hora en PostgreSQL. "
  "GET /analytics/live cuenta por event_ts y refleja un evento nuevo en 1–2 s.", "Camino rápido (segundos):")
B("el mismo consumidor deja los eventos crudos en S3 (JSON gzip, un objeto por minuto). Un ETL "
  "en SQL de Athena (CTAS) deduplica, fecha por event_ts, resuelve la versión de la ruta vigente ese día y "
  "reconstruye un esquema estrella en Parquet registrado en el Glue Data Catalog. Se refresca en micro-lotes cada "
  "10 minutos, y solo si llegaron eventos nuevos, o cuando se llama POST /admin/refresh-star.",
  "Camino analítico (minutos):")
P("Lo siempre encendido es lo mismo del parcial 2: una EC2 t3.small con la API, PostgreSQL y ahora el "
  "consumidor. El stream (un shard aprovisionado) solo existe mientras se prueba: se crea y se borra con un script. "
  "Athena y Glue no cobran mientras no se usan.")

# ======================================================================================= 2
H("2. Arquitectura desplegada")
fig(os.path.join(HERE, "img", "arquitectura.png"),
    "Figura 1. Arquitectura desplegada. Azul: procesos dentro de la EC2. Naranja: servicios administrados de AWS.")
table(["Componente", "Recurso real", "Función"], [
    ["Cómputo", "EC2 t3.small (Amazon Linux 2023), Elastic IP 100.57.230.108, perfil LabInstanceProfile",
     "API FastAPI (2 procesos uvicorn), consumidor del stream y PostgreSQL 15, gestionados con systemd"],
    ["Base transaccional", "PostgreSQL 15 local, solo localhost",
     "flight, reservation; live_event (vista en vivo); consumer_checkpoint; etl_run"],
    ["Stream", "Kinesis airline-events: PROVISIONED, 1 shard, 24 h, 0 consumidores EFO",
     "Transporte de eventos. Se crea con infra/stream_create.sh y se borra con infra/stream_delete.sh"],
    ["Landing zone", "s3://airline-p3-922632865072/raw/events/", "JSON por líneas, gzip, solo se agrega (append-only)"],
    ["Estrella", "s3://…/star/<tabla>/run=<id>/ en Parquet Snappy", "5 tablas; fact_search particionada por mes"],
    ["Catálogo", "Glue Data Catalog, base airline_star", "Tablas de la estrella, landing (raw_events) y referencia (ref_*)"],
    ["Consulta", "Athena, workgroup airline-p3", "Límite de 1.000.000.000 bytes por consulta (R10)"],
], [3.0, 6.5, 7.0])

# ======================================================================================= 3
H("3. Decisiones de diseño y su justificación (sección 5)")
P("Cada decisión cita el requisito que la motiva y los pilares del AWS Well-Architected Framework: Excelencia "
  "Operacional (EO), Seguridad (SEG), Fiabilidad (FIA), Eficiencia de Rendimiento (REN), Optimización de Costos "
  "(COS) y Sostenibilidad (SOS).")

H("3.1 Qué entra al stream y qué no", 2)
P("Al stream entran tres tipos de evento con el contrato A.1: envoltorio común (event_id UUID, event_type, event_ts "
  "del momento en que ocurrió, schema_version = 1) y los campos propios de cada tipo. No entran el nombre del pasajero "
  "ni otros datos personales (SEG): la reserva viaja con reservation_id, y quien necesite al pasajero lo busca en la "
  "base transaccional con permisos. La clave de partición es session_id para las búsquedas y flight_id para las "
  "reservas. Así, los eventos de una misma sesión o de un mismo vuelo conservan su orden dentro del shard.")
table(["", "search_performed", "reservation_created / reservation_cancelled"], [
    ["Frecuencia", "Muy alta (~93 % del volumen)", "Baja (~7 %)"],
    ["Qué pasa si se pierde uno", "Una búsqueda menos en un conteo de miles: error estadístico despreciable",
     "Un ingreso que no aparece o una cancelación fantasma: el reporte financiero queda mal"],
    ["Qué no puede pasar", "Que el usuario espere a Kinesis para ver resultados (R2)",
     "Que el evento se pierda o describa una reserva que no existe (R1)"],
    ["Política implementada", "Cola en memoria, put_nowait; si la cola se llena o falla 5 veces, se descarta y se cuenta",
     "Se publica después del COMMIT; se reintenta sin límite mientras el proceso viva"],
], [3.2, 6.4, 6.9])
P("Por qué las búsquedas encajan en Kinesis y las reservas son delicadas. Las búsquedas son un flujo masivo, "
  "tolerante a pérdidas y con valor en agregado: Kinesis absorbe ráfagas (1.000 registros/s por shard) y permite "
  "varios lectores. Una reserva, en cambio, ya es una transacción de negocio que vive en PostgreSQL. Su evento es una "
  "copia, y publicarla en otro sistema crea el problema de la doble escritura: el COMMIT puede funcionar y el "
  "PutRecords no, o al revés. Por eso se publica después del COMMIT (nunca hay evento de una reserva que no existe) "
  "y con reintentos que reutilizan el mismo event_id: un reintento puede duplicar y el ETL lo quita, pero no "
  "pierde.", "")
P("En producción: outbox transaccional. El riesgo que queda es que el proceso muera con eventos de reserva en "
  "memoria. La solución es un outbox: en la MISMA transacción que inserta la reserva se inserta una fila en una "
  "tabla outbox(event_id, payload, published_at). Un publicador lee las filas pendientes, las envía con PutRecords "
  "y marca published_at. Si cae a mitad de camino, al volver reenvía las que siguen pendientes: entrega al menos una "
  "vez, con el mismo event_id. Otra opción es CDC sobre el WAL de PostgreSQL (Debezium o DMS). Pilares: FIA (no se "
  "pierde un ingreso) y REN (el usuario no espera a Kinesis).", "")

H("3.2 Dos caminos: por qué la vista en vivo no usa Athena y la estrella no se actualiza por evento", 2)
table(["", "Camino rápido (/analytics/live)", "Camino analítico (estrella)"], [
    ["Pregunta", "¿Cuántos buscan y reservan en los últimos minutos?", "Ingresos, conversión y cancelaciones por fecha, ruta y clase"],
    ["Latencia exigida", "≤ 10 s (R3); medido 0,4 s", "Minutos; refresco completo en 22 s (medido por el harness), límite 15 min (R8)"],
    ["Fuente", "Consumidor del stream → live_event en PostgreSQL", "Landing zone S3 → CTAS de Athena → Parquet"],
    ["Ventana", "Última hora como máximo, por event_ts", "Todo el histórico"],
], [3.0, 6.5, 7.0])
P("La vista en vivo no puede leer Athena por tres razones. Cada consulta tarda entre 1 y 3 s solo en arrancar. La "
  "estrella tiene minutos de atraso, porque depende de un lote en S3 y de un refresco. Y cada consulta cuesta como "
  "mínimo 10 MB facturados: un panel que se refresca cada 5 s serían 17.000 consultas al día, unos US$ 0,85 diarios "
  "para contar unos cientos de eventos. Leer el stream da segundos de latencia y cuesta cero por consulta (R3; REN, "
  "COS). El consumidor guarda los eventos recientes con su event_ts en una tabla pequeña (event_id como PK, que "
  "deduplica las reentregas). El endpoint cuenta WHERE event_ts > now() - ventana. Por eso un evento viejo "
  "reinyectado nunca aparece en la vista, y además el consumidor descarta los que tienen más de una hora.")
P("La estrella se refresca cada pocos minutos y no por evento. Parquet y S3 son inmutables: \"actualizar\" una fila "
  "significa reescribir un archivo. Hacerlo por evento produciría miles de archivos diminutos (el problema de los "
  "archivos pequeños: cada consulta abriría miles de objetos y sería más lenta y cara), un registro de partición por "
  "evento y una consulta de Athena por evento (10 MB mínimos × ~2.150 eventos/día ≈ US$ 3/mes solo en escrituras, "
  "contra US$ 0,30 con micro-lotes). Además, la deduplicación y los eventos tardíos requieren mirar el lote completo: "
  "un evento duplicado puede llegar 2.000 posiciones después del original. Con micro-lotes cada 10 minutos, el "
  "costo es proporcional a los refrescos y no a los eventos (COS, SOS, REN).")

H("3.3 Landing zone: consumidor propio y no Firehose", 2)
P("Las alternativas eran Amazon Data Firehose (entrega administrada) y un consumidor propio. Se eligió el consumidor "
  "propio porque ya hacía falta uno para la vista en vivo, y el mismo proceso cubre los dos caminos con UNA sola "
  "lectura del shard.")
table(["Criterio", "Firehose", "Consumidor propio (elegido)"], [
    ["Lecturas del shard", "Firehose lee 1 vez/s, además del lector de la vista en vivo: 2 lectores",
     "1 lector para los dos caminos. Un shard admite 5 GetRecords/s compartidos: el harness también lee el stream (R1, R2) y con 3 lectores habría throttling"],
    ["Latencia hasta S3", "Buffer configurable (60 s típico)", "Lote cada 60 s (medido: el replay de 20.000 eventos llega en el primer sondeo de R4)"],
    ["Costo", "US$ 0,029/GB con redondeo a 5 KB por registro: ~65.000 eventos/mes ≈ 0,32 GB ≈ US$ 0,01", "US$ 0: corre en la EC2 que ya existe; ~1 PUT de S3 por minuto mientras hay stream"],
    ["Operación", "Administrado, con reintentos incluidos", "Código propio (≈150 líneas): checkpoint en PostgreSQL y reinicio con systemd"],
    ["Servicios", "Un servicio más y un rol de entrega", "Ninguno nuevo"],
], [3.0, 6.3, 7.2])
P("Garantías del consumidor. Entrega al menos una vez: escribe el objeto en S3 y después guarda el checkpoint (último "
  "número de secuencia). Si se cae entre las dos operaciones, relee desde el checkpoint y vuelve a escribir el mismo "
  "lote con el mismo nombre (shard + primera y última secuencia), así que lo sobrescribe en vez de duplicarlo. Los "
  "duplicados que aun así lleguen (por ejemplo, los del productor) los elimina el ETL. Costo de la decisión: si el "
  "volumen creciera a varios shards, o si el equipo no quisiera operar código, Firehose sería la opción. "
  "Pilares: COS, REN, FIA (checkpoint y reinicio automático), EO (con Firehose sería mejor).")

H("3.4 Diseño del esquema estrella", 2)
P("El diseño parte de las preguntas de negocio de la sección 4.3. Para cada una se fijó la medida, la tabla de "
  "hechos y las dimensiones que necesita:")
table(["ID", "Medida", "Hecho", "Dimensiones y atributos que usa"], [
    ["Q1", "SUM(revenue_cents)", "fact_booking_event", "dim_date.year, month · dim_fare_class.fare_class"],
    ["Q2", "SUM(bookings), SUM(cancellations) → tasa", "fact_booking_event", "dim_route.route"],
    ["Q3", "SUM(bookings)", "fact_booking_event", "dim_date.weekday_name"],
    ["Q4", "SUM(revenue_cents), top 10", "fact_booking_event", "dim_route.route"],
    ["Q5", "SUM(revenue_cents)", "fact_booking_event", "dim_route.route_category (versión vigente, SCD2) · dim_date.month"],
    ["Q6", "COUNT(searches) y SUM(bookings) → conversión", "fact_search + fact_booking_event", "dim_route (conformada)"],
    ["Q7", "searches y bookings", "fact_search + fact_booking_event", "dim_date.is_holiday (conformada)"],
    ["Q8", "SUM(bookings)", "fact_booking_event", "dim_date.is_long_weekend"],
], [1.0, 4.8, 3.9, 6.8])
P("Matriz de bus (pregunta o hecho frente a dimensión):", "")
X = "●"
table(["", "dim_date", "dim_route (SCD2)", "dim_fare_class"], [
    ["**fact_search", X, X, "—"], ["**fact_booking_event", X, X, X],
    ["Q1", X, "", X], ["Q2", "", X, ""], ["Q3", X, "", ""], ["Q4", "", X, ""],
    ["Q5", X, X + " (as-of)", ""], ["Q6", "", X + " (ambos hechos)", ""], ["Q7", X + " (ambos hechos)", "", ""], ["Q8", X, "", ""],
], [4.5, 4.0, 4.0, 4.0])
fig(os.path.join(HERE, "img", "estrella.png"),
    "Figura 2. Esquema estrella con el grano de cada hecho. En cursiva, los atributos añadidos más allá del contrato.")
P("Grano. fact_search tiene una fila por evento de búsqueda distinto. fact_booking_event tiene una fila por evento "
  "de reserva distinto: una creación y su cancelación son dos filas con signos opuestos en revenue_cents. Ese grano "
  "atómico contesta Q1–Q8 sin pre-agregar y permite sumar el ingreso neto con un SUM simple. No se usa una fila por "
  "reserva actualizada al cancelarse porque eso exigiría UPDATE sobre Parquet y perdería la fecha de la cancelación, "
  "que Q1 necesita: el ingreso se resta en el mes en que se cancela.", "")
P("Dimensiones conformadas. dim_date y dim_route las comparten los dos hechos con las mismas claves y atributos. "
  "Eso permite \"drill-across\": la conversión por ruta (Q6) y la comparación en festivos (Q7) se calculan con los "
  "dos hechos agregados por el mismo atributo. dim_fare_class solo aplica a reservas: una búsqueda no tiene clase.", "")
table(["Atributo añadido", "Tabla", "Por qué"], [
    ["month_name, year_month, day_of_month", "dim_date", "Jerarquía año → trimestre → mes → día para informes; year_month evita armar el texto en cada consulta"],
    ["version", "dim_route", "Número de versión SCD2 legible en la sustentación y en auditorías"],
    ["Miembro 0 = UNKNOWN", "dim_route, dim_fare_class", "Una búsqueda a una ruta fuera de la referencia (p. ej. BOG-XYZ) no se pierde ni queda huérfana (R6): apunta al miembro desconocido"],
    ["is_premium", "dim_fare_class", "Permite agrupar clases si se agregan más (PREMIUM_ECONOMY, etc.)"],
    ["event_ts, travel_date, days_to_travel", "fact_search", "Antelación de la búsqueda: atributo de análisis de demanda sin volver a la landing zone"],
    ["flight_id, flight_date, price_cents, event_ts", "fact_booking_event", "Dimensiones degeneradas para trazar un evento hasta la reserva y su vuelo"],
], [5.0, 3.5, 8.0])
P("dim_date enriquecida. Se genera en SQL con un día por fila desde 2023-01-01 hasta 2027-12-31 (1.826 filas): "
  "weekday con day_of_week (1 = lunes), el nombre del día en inglés desde un arreglo fijo (no depende del locale), "
  "el trimestre y los festivos con un LEFT JOIN a holidays_ref.csv. is_long_weekend sigue la definición del "
  "enunciado: es verdadero para un festivo que cae en lunes o en viernes, y para el sábado y el domingo de ese "
  "puente. Un festivo en martes o jueves no forma puente.", "")

H("3.5 ETL: elección del proceso", 2)
P("La transformación es: deduplicar por event_id; asignar la fecha por event_ts; resolver claves sustitutas y la "
  "versión de la ruta vigente ese día; escribir Parquet; registrar particiones. Se compararon cuatro alternativas con "
  "el volumen real (~2.150 eventos/día, el replay de 20.000 eventos y la reconstrucción completa):")
table(["Criterio", "Athena CTAS (elegido)", "Lambda + DuckDB", "Glue job (Spark)", "EMR (parcial 2)"], [
    ["Costo por corrida", "~10 consultas × 10 MB mínimos = 100 MB → US$ 0,0005", "2 GB × ~20 s = 40 GB-s → US$ 0,0007", "2 DPU × 1 min mínimo × 0,44 → ≥ US$ 0,015", "2 × m4.large ~10 min → ~US$ 0,04 + 8 h normalizadas"],
    ["Costo al mes (~500 refrescos)", "US$ 0,25", "US$ 0,35", "≥ US$ 7,30", "~US$ 20 (inviable)"],
    ["Arranque vs. límite de 15 min", "0 s: Athena siempre está listo. Medido: 19–23 s de punta a punta", "1–5 s en frío", "30–60 s (Glue 4) a varios minutos", "~7–9 min solo en aprovisionar (medido en el parcial 2): consume medio límite"],
    ["Crecimiento de volumen", "Escala a TB sin cambios; el costo crece lineal con los bytes leídos", "Tope de 10 GB de RAM y 15 min por invocación", "Escala horizontal con más DPU", "Escala, pero es el más caro"],
    ["Operación", "Solo SQL, lanzado desde el backend; Glue registra particiones solo", "Empaquetar DuckDB como capa, registrar particiones a mano", "Script Spark, rol y job", "Cluster, bootstrap, auto-terminación"],
    ["Idempotencia", "Reconstrucción completa en carpeta nueva run=<id>: re-ejecutar no duplica", "Igual si se diseña así", "Igual si se diseña así", "Igual si se diseña así"],
], [2.6, 3.9, 3.2, 3.2, 3.6], size=8)
P("Decisión: Athena CTAS lanzado desde el backend. Es la opción más barata, la única sin tiempo de arranque, y "
  "no agrega servicios. Cada refresco: (1) crea si no existen las tablas externas sobre la landing zone y los CSV de "
  "referencia; (2) para cada tabla, DROP TABLE y CREATE TABLE AS SELECT en s3://…/star/<tabla>/run=<id>/, "
  "primero las dimensiones y después los hechos; (3) borra las carpetas de corridas anteriores. CTAS con "
  "partitioned_by registra él mismo las particiones de fact_search en Glue, sin MSCK REPAIR. El estado de cada "
  "corrida queda en la tabla etl_run de PostgreSQL, así que cualquier proceso uvicorn responde "
  "GET /admin/refresh-status. Las corridas se serializan: una petición explícita mientras otra corre se encola "
  "detrás de ella y no reutiliza la corrida anterior, que pudo haber empezado antes de que llegaran los últimos "
  "eventos. Pilares: COS, SOS (no hay cómputo encendido esperando), EO (solo SQL versionado), FIA (idempotente).", "")
P("Cuándo se cambiaría. La reconstrucción completa lee toda la landing zone en cada corrida. Con el volumen actual "
  "(~0,1 MB/día comprimido) el límite de 1 GB por consulta del workgroup tardaría décadas en alcanzarse. Con 100× "
  "más tráfico, o si el refresco pasara de unos minutos, se haría incremental: particionar raw_events por fecha de "
  "llegada, recalcular solo los meses tocados por los eventos nuevos y reemplazar esas particiones de los hechos con "
  "INSERT INTO, deduplicando contra lo ya cargado. Si la transformación necesitara lógica que SQL no expresa bien "
  "(sesionización, ML), se pasaría a un Glue job.", "")
P("Desventaja declarada: entre el DROP y el fin del CTAS (~2 s por tabla) la tabla no existe para quien la consulte. "
  "Para un analista basta con reintentar. En producción se apuntarían vistas a la versión nueva, o se usaría una "
  "tabla Iceberg con commits atómicos.", "", italic=True)

H("3.6 Dimensión lentamente cambiante (route_category)", 2)
P("Por qué tipo 2. La categoría de una ruta (REGIONAL o TRUNK) cambia en el tiempo: en el seed 190, 4 de las 12 rutas "
  "cambian el 2025-02-01. Q5 pide el ingreso por la categoría que la ruta tenía el día del evento. En tipo 2 cada "
  "versión es una fila con su propia route_key, valid_from (inclusivo), valid_to (exclusivo; la vigente tiene "
  "9999-12-31) e is_current. valid_to se calcula con LEAD(effective_date) sobre el historial.", "")
P("Qué contestaría mal un tipo 1. El tipo 1 sobrescribe la categoría y solo guarda la actual. Todo el ingreso de "
  "enero de una ruta que pasó de REGIONAL a TRUNK en febrero quedaría contado como TRUNK: Q5 movería ingresos entre "
  "categorías en los meses anteriores al cambio, y los informes ya publicados cambiarían retroactivamente.", "")
P("Versión para un evento tardío. La clave no se resuelve con la fecha de llegada ni con is_current, sino con un "
  "as-of join por la fecha del evento: route = … AND fecha_evento >= valid_from AND fecha_evento < valid_to. Un "
  "evento del 20 de enero que llega en marzo toma la versión de enero. Como la estrella se reconstruye en cada "
  "refresco, un evento tardío entra en la corrida siguiente con su fecha y su versión correctas.", "")

H("3.7 Eventos sucios: duplicados, tardíos y fuera de orden", 2)
B("ROW_NUMBER() OVER (PARTITION BY event_id) = 1 sobre toda la landing zone. Un reintento del productor reutiliza "
  "el event_id, así que es el mismo evento. Que la deduplicación sea global y no por lote es lo que permite atrapar "
  "un duplicado que llega minutos después. En la vista en vivo deduplica la PK de live_event.", "Duplicados (3 %):")
B("date_key, el mes de la partición y la versión de la ruta salen de event_ts, nunca de la hora de llegada ni del "
  "nombre del objeto en S3. Como cada refresco reconstruye todo, un evento tardío produce el mismo resultado que si "
  "hubiera llegado a tiempo (verificado en R8 contra el conteo por fecha del oráculo).", "Tardíos (2 %):")
B("no cambian nada en la estrella, porque nada depende del orden de llegada: la agregación es conmutativa y el "
  "as-of join usa la fecha. Solo serían un problema con un estado que dependa del orden (por ejemplo \"última "
  "categoría vista\") o con ventanas cerradas por tiempo de llegada. Por eso la vista en vivo cuenta por event_ts y "
  "no por llegada.", "Fuera de orden (1 %):")

H("3.8 Costo y ciclo de vida", 2)
table(["Recurso", "Existe", "Por qué"], [
    ["EC2 t3.small + EBS 8 GB + Elastic IP", "Siempre", "Atiende a los clientes; la IP fija evita entregar una URL muerta"],
    ["Bucket S3 (landing, star, ref, athena-results)", "Siempre", "Almacenamiento barato; los resultados de Athena expiran a los 7 días"],
    ["Glue Data Catalog y workgroup de Athena", "Siempre", "Solo metadatos: no cobran estando quietos"],
    ["Stream de Kinesis (1 shard)", "Solo mientras se prueba", "Cobra por hora de existencia aunque no reciba nada: US$ 10,95/mes si quedara 24×7"],
    ["Consultas de Athena (ETL)", "Solo cuando hay eventos nuevos", "El timer de 10 min no lanza nada si la landing zone no cambió"],
], [6.0, 3.5, 7.0])
H("Tabla de justificación de servicios", 3)
table(["Servicio", "Alternativa considerada", "Requisito", "Pilares"], [
    ["Kinesis Data Streams, aprovisionado, 1 shard", "On-demand (US$ 0,04/h por stream + US$ 0,08/GB ≈ US$ 29/mes 24×7); SQS (un solo consumidor, sin relectura)", "R1–R4, R11", "COS, REN"],
    ["EC2 t3.small (API + consumidor + PostgreSQL)", "Lambda como consumidor del stream; RDS", "R1–R3, R12", "COS, EO"],
    ["Consumidor propio → S3", "Amazon Data Firehose", "R4", "COS, REN, FIA"],
    ["Amazon S3", "EBS (no lo lee Athena)", "R4, R5", "FIA, COS, SOS"],
    ["Athena CTAS como ETL", "Lambda + DuckDB, Glue job, EMR", "R5–R10", "COS, SOS, EO"],
    ["Glue Data Catalog", "Crawler (cobra por DPU y adivina tipos)", "R5", "EO, COS"],
    ["Workgroup con límite de 1 GB", "Sin límite: una consulta mal escrita podría leer todo", "R10", "COS, SEG"],
    ["IAM LabRole / LabInstanceProfile", "Claves de acceso en el servidor", "Todos", "SEG"],
], [4.6, 6.2, 2.4, 3.3])
H("Proyección de costos (cost_projection.yaml)", 3)
P("Supuestos: backend 24×7; ~2.000 búsquedas y ~150 reservas diarias (~0,5 MB/día de eventos); el stream existe "
  "~80 h al mes (pruebas y demostraciones); ~500 refrescos con datos nuevos al mes; ~1.000 consultas de analistas. "
  "Precios on-demand de us-east-1.")
table(["Servicio", "Detalle", "USD/mes"], [
    ["EC2", "t3.small 24×7: 730 h × 0,0208", "15,18"], ["EBS", "gp3 de 8 GB", "0,64"],
    ["VPC (IPv4 pública)", "Elastic IP: 730 h × 0,005", "3,65"],
    ["Kinesis", "1 shard × 80 h × 0,015 + unidades PUT", "1,21"],
    ["S3", "~0,3 GB + ~5.000 PUT del consumidor", "0,05"],
    ["Athena", "~6.000 consultas × 10 MB mínimos ≈ 60 GB × US$ 5/TB", "0,30"],
    ["Glue Data Catalog", "9 tablas, muy por debajo del millón de objetos gratis", "0,00"],
    ["**Total", "", "**21,03"],
], [4.0, 9.5, 3.0])
P("Narrativa. El 90 % del gasto es capacidad siempre encendida (EC2 e IP), no consumo. Todo el camino nuevo de este "
  "parcial (stream, landing, ETL y estrella) suma US$ 1,56/mes porque solo existe o solo cobra cuando trabaja: "
  "el shard se crea y se borra por script, Athena no cobra estando quieta y el timer no consulta si no hay "
  "eventos nuevos. El error de costo más fácil de cometer sería dejar el shard 24×7 (+US$ 9,74) o usar modo on-demand "
  "(+US$ 28). Con 10× más tráfico, 1 shard sigue sobrando (1.000 registros/s frente a ~0,25/s en promedio) y Athena "
  "pasaría a ~US$ 0,50. Las palancas siguientes son las del parcial 2: Savings Plan o t4g.small ARM para la EC2. "
  "Pilares: COS, SOS (no hay cómputo ocioso en el camino analítico).", "")

# ======================================================================================= 4
H("4. Implementación y trazabilidad")
table(["Req", "Componente y archivo", "Cómo se cumple"], [
    ["R1", "backend/app/main.py, publisher.py", "Un evento por acción con new_event(); PK session_id / flight_id; sin passenger_name"],
    ["R2", "publisher.py", "put_nowait en la petición; hilo de fondo con PutRecords por lotes de 500; reintenta solo los registros rechazados"],
    ["R3", "consumer/consumer.py, main.py /analytics/live", "live_event por event_ts; descarta eventos con más de 1 h"],
    ["R4", "consumer/consumer.py", "Objeto gzip cada 60 s + checkpoint"],
    ["R5", "backend/app/star_sql.py", "CTAS con tipos explícitos (CAST … AS INTEGER, DATE, BOOLEAN), Parquet, partitioned_by month"],
    ["R6", "star_sql.py", "Claves sustitutas con row_number; miembro 0 para lo desconocido; dedupe por event_id"],
    ["R7", "star_sql.py", "Medidas y atributos de la sección 3.4"],
    ["R8", "star.py, star_sql.py", "Dedupe global, fecha por event_ts, refresco serializado (22 s medidos)"],
    ["R9", "DIM_ROUTE + as-of join en los hechos", "LEAD() para valid_to; join por rango de fechas"],
    ["R10", "infra/01_bucket_athena.sh", "Partición por mes; workgroup con BytesScannedCutoffPerQuery = 1.000.000.000"],
    ["R11", "infra/stream_create.sh / stream_delete.sh", "PROVISIONED, 1 shard, 24 h, sin EFO"],
    ["R12", "cost_projection.yaml", "US$ 21,03 con Kinesis, S3 y Athena listados"],
], [1.2, 5.3, 10.0])
P("Validación del ETL antes del harness. infra/validate_star.py sube a la landing zone los 20.509 eventos sucios "
  "del seed 190 sin pasar por Kinesis, corre el mismo SQL que el backend y compara Q1–Q8 y la deduplicación con el "
  "oráculo del harness. Todo cuadró antes de la primera corrida completa.", "")

# ======================================================================================= 5
H("5. Ejecución del harness (sección 6)")
P("Se copió config.yaml (seed 190, URL http://100.57.230.108:8000, stream airline-events, landing "
  "s3://airline-p3-922632865072/raw/events/, base airline_star, workgroup airline-p3) y cost_projection.yaml a la "
  "carpeta del harness, y se corrió pytest con las credenciales del Learner Lab en ~/.aws/credentials.")
if rep:
    rows = []
    reqs = rep["requirements"]
    items = reqs.items() if isinstance(reqs, dict) else [(r["id"], r) for r in reqs]
    for rid, r in items:
        rows.append([rid, r.get("title", ""), r["status"], f"{r['points']:g}/{r['weight']:g}"])
    rows.append(["**Total", "", "", f"**{rep['points']:g}/{rep['max_points']:g}"])
    table(["Req", "Título", "Estado", "Puntos"], rows, [1.3, 9.5, 2.7, 3.0])
    H("Evidencia registrada por el harness", 3)
    for rid, r in items:
        for n in r.get("notes", []) or r.get("evidence", []):
            B(str(n), f"{rid}:")
else:
    P("(pendiente: correr pytest y regenerar este documento)", italic=True)

H("Hallazgos del despliegue", 3)
table(["#", "Síntoma", "Causa", "Corrección"], [
    ["H-1", "CTAS rechazado: \"external_location … workgroup enforces a centralized output location\"",
     "El workgroup forzaba su configuración, y eso prohíbe external_location", "EnforceWorkGroupConfiguration = false; el límite de 1 GB por consulta se aplica igual"],
    ["H-2", "NOT_SUPPORTED: Incorrect timestamp precision … column full_date",
     "sequence(date, date, INTERVAL '1' DAY) devuelve timestamps en Athena", "Secuencia de enteros + date_add('day', n, DATE '2023-01-01')"],
    ["H-3", "Primera corrida del harness: 23,5/70 con \"Could not connect to the endpoint\"",
     "Se cayó la conexión a internet del PC desde el que corría el harness (no el sistema)", "Se repitió la corrida"],
    ["H-4", "Segunda corrida: R1–R4, R11 y R12 pasan; la estrella falla con el error de H-2",
     "La EC2 seguía con el código anterior a la corrección (el SQL se validó desde el PC)", "infra/04_redeploy.sh por SSM; tercera corrida: 70/70"],
    ["H-5", "Riesgo: el harness y los dos consumidores leen el mismo shard",
     "Límite de 5 GetRecords/s por shard", "Un solo consumidor para los dos caminos (sección 3.3), sondeo cada 1 s"],
    ["H-6", "Al redesplegar desde Windows, los scripts armaban nombres de recursos con un carácter extraño al final",
     "El AWS CLI de Windows termina cada salida con un retorno de carro (CR); los scripts de infra/ están escritos para Linux", "Un envoltorio del comando aws que elimina ese carácter; los scripts no cambiaron"],
    ["H-7", "La copia del harness usada en el redespliegue no arrancaba (ImportError de harness.report)",
     "Al copiar el proyecto se excluyó por error harness/report.py", "Se restauró desde el ZIP del docente y se verificó que el harness quedara idéntico; corrida final 70/70"],
], [1.0, 5.0, 5.0, 5.5])

# ======================================================================================= 6
H("6. Impacto de cambios (preparación para la sustentación)")
table(["Si el docente pide…", "Qué se modifica", "Qué se vuelve a correr", "Requisitos afectados"], [
    ["Añadir una medida (p. ej. descuento) a fact_booking_event", "Campo nuevo en el evento (publisher/main) + columna en FACT_BOOKING", "Redeploy + refresh-star", "R1 (contrato del evento), R5, R7"],
    ["Añadir un atributo a dim_route (p. ej. distancia)", "Columna en routes_ref + DIM_ROUTE y la tabla ref_routes", "Subir la referencia + refresh-star", "R5, R9"],
    ["Contar también reservas en la vista en vivo por ruta", "live_event guarda route; GROUP BY en /analytics/live", "Redeploy", "R3"],
    ["Que fact_booking_event también se particione por mes", "partitioned_by en el CTAS + columna month al final", "refresh-star", "R5, R10"],
    ["Otra categoría de ruta con fecha nueva", "Fila en route_category_history.csv", "Subir CSV + refresh-star (el as-of join ya lo resuelve)", "R9"],
    ["Usar Firehose en vez del consumidor", "Crear el delivery stream; el consumidor queda solo para la vista en vivo", "Script nuevo", "R4, R11 (lectores)"],
], [4.2, 4.6, 3.8, 3.9], size=8.5)

# ======================================================================================= 7
H("7. Desviaciones y riesgos declarados")
table(["#", "Desviación", "En producción"], [
    ["D-1", "Los eventos de reserva en memoria se pierden si el proceso muere antes de publicarlos", "Outbox transaccional o CDC (sección 3.1)"],
    ["D-2", "Durante el refresco hay ~2 s por tabla en que la tabla no existe", "Vistas que apuntan a la versión, o Iceberg"],
    ["D-3", "PostgreSQL sin backups automáticos (heredado del parcial 2)", "pg_dump diario a S3 o RDS"],
    ["D-4", "HTTP sin TLS y endpoints /admin sin autenticación (los usa el harness)", "ALB + ACM y autenticación"],
    ["D-5", "Rol LabRole compartido, sin mínimo privilegio", "Rol propio: kinesis:PutRecords/GetRecords, s3 en 3 prefijos, athena y glue"],
    ["D-6", "GET /analytics/occupancy del parcial 2 no se desplegó en esta cuenta (su tabla route_month_metrics está en la cuenta del parcial 2)", "Volver a cargar el histórico curado si se requiere"],
], [1.0, 9.0, 6.5])

# ======================================================================================= 8
H("8. Repositorio y reproducción")
P("https://github.com/JoSker51/parcial-final-big-data (rama main): código, scripts, config.yaml, cost_projection.yaml, report.md y este documento en Word, PDF y LaTeX.", bold_lead="Repositorio en GitHub:")
table(["Ruta", "Contenido"], [
    ["backend/app/main.py", "API: endpoints del parcial 2 + cancelación, vista en vivo y refresco"],
    ["backend/app/publisher.py", "Publicación asíncrona a Kinesis con reintentos"],
    ["backend/app/star_sql.py, star.py", "SQL del ETL (CTAS) y orquestador del refresco"],
    ["backend/sql/schema.sql", "Tablas de PostgreSQL"],
    ["consumer/consumer.py", "Consumidor único: vista en vivo + landing zone"],
    ["infra/01_bucket_athena.sh", "Bucket, referencia del seed, base de Glue y workgroup"],
    ["infra/stream_create.sh / stream_delete.sh", "Crear y borrar el stream"],
    ["infra/03_ec2.sh, 04_redeploy.sh, ec2_install.sh", "EC2, servicios systemd y timer de 10 min"],
    ["infra/validate_star.py", "Validación del ETL contra el oráculo"],
    ["config.yaml, cost_projection.yaml, report.md", "Configuración del harness (sin credenciales), proyección y reporte"],
], [6.0, 10.5])
P("Orden desde Git Bash: bash infra/01_bucket_athena.sh → bash infra/03_ec2.sh → bash infra/stream_create.sh → "
  "pytest en la carpeta del harness → bash infra/stream_delete.sh al terminar.")

# ======================================================================================= anexo
H("Anexo A. Bitácora de prompts")
P("Asistente: Claude (Opus 5.5) en Claude Code. Se usó para leer el enunciado y el código del harness, escribir el "
  "backend, el consumidor, el SQL del ETL y los scripts de AWS, diagnosticar fallos y redactar este documento. Cada "
  "entrada registra el prompt real, lo que produjo y lo que decidió o corrigió el equipo.")
for pid, prompt, prod, dec in [
    ("P-01 · Encuadre", "\"desarrolla estos dos documentos\" (enunciado del parcial 3 y harness)",
     "Lectura del enunciado, de los tests, del oráculo y de los umbrales; recuperación de las decisiones del parcial 2 (seed 190, EC2 con PostgreSQL local).",
     "El equipo confirmó continuar sobre el diseño del parcial 2."),
    ("P-02 · Cuenta del laboratorio", "\"¿sobre cuál lo vas a hacer para ir prendiendo el lab?\" / \"¿cuál de esos cuatro?\"",
     "Criterio para elegir el Learner Lab por número de cuenta y presupuesto.",
     "El desarrollo se hizo en la cuenta 339712820039; la versión que se entrega está desplegada en la cuenta 922632865072 (sección 5). Las credenciales se guardan solo en ~/.aws/credentials, nunca en el repositorio ni en el chat."),
    ("P-03 · Diseño", "(decisiones discutidas a partir del análisis del harness)",
     "Consumidor propio en vez de Firehose por el límite de 5 lecturas/s por shard; ETL con Athena CTAS; refresco serializado.",
     "Completar: qué discutió, aceptó o cambió el equipo."),
    ("P-04 · Errores de Athena", "(errores H-1 y H-2 en la validación del ETL)",
     "Diagnóstico y corrección del workgroup y de la secuencia de fechas.",
     "Completar."),
    ("P-05 · Documento", "(generación de este documento)", "Este documento y los diagramas.",
     "Completar: qué revisó, cambió o rechazó el equipo al leer el borrador."),
    ("P-06 · Revisión de la solución", "\"mira la solución que le dio mi compañero, dime si está bien hecho lo que hizo\"",
     "Revisión del código, de los scripts y del documento contra el enunciado. Se comparó la copia del harness con el ZIP del docente: idéntica, así que el 70/70 era válido. Riesgos señalados: el stream no existe entre sesiones y el refresco automático puede reconstruir las tablas durante la calificación.",
     "El equipo decidió desplegar el sistema también en la cuenta del segundo integrante y entregar con ese despliegue."),
    ("P-07 · Despliegue en la segunda cuenta", "\"¿podemos montarlo en mi learners lab?\"",
     "Despliegue completo con los mismos scripts en la cuenta 922632865072 (bucket, Glue, workgroup, EC2 con Elastic IP 100.57.230.108 y stream) y corrida del harness: 70/70. Hallazgos H-6 y H-7.",
     "Se borró el stream al terminar para no pagar el shard; se recrea con infra/stream_create.sh antes de la calificación."),
]:
    H(pid, 3)
    table(["Campo", "Contenido"], [["Prompt", prompt], ["Qué produjo", prod], ["Decisión o corrección del equipo", dec]], [4.0, 12.5])

out = os.path.join(HERE, "PARCIAL3-DOCUMENTO.docx")
doc.save(out)
print("wrote", out)

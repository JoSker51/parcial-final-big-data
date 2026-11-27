import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://airline:airline@localhost:5432/airline")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

# Camino de eventos
KINESIS_STREAM = os.getenv("KINESIS_STREAM", "airline-events")
PUBLISH_ENABLED = os.getenv("PUBLISH_ENABLED", "1") == "1"   # 0 en pruebas locales sin AWS

# Camino analítico (ETL del esquema estrella con Athena)
BUCKET = os.getenv("BUCKET", "")
ATHENA_DATABASE = os.getenv("ATHENA_DATABASE", "airline_star")
ATHENA_WORKGROUP = os.getenv("ATHENA_WORKGROUP", "airline-p3")

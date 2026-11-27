#!/usr/bin/env bash
# Recursos permanentes y baratos: bucket S3 (landing zone, estrella, referencia, resultados de Athena),
# base de datos de Glue y workgroup de Athena con límite de 1 GB por consulta (R10).
# Idempotente: se puede correr varias veces.
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/env.sh
PY=${PY:-python}

aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || aws s3api create-bucket --bucket "$BUCKET"
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
# Los resultados de Athena expiran a los 7 días (costo y sostenibilidad).
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration '{
  "Rules": [{"ID": "athena-results-7d", "Status": "Enabled", "Filter": {"Prefix": "athena-results/"},
             "Expiration": {"Days": 7}}]}'

# Archivos de referencia generados con el seed del equipo (finales de línea LF para Athena).
HARNESS=${HARNESS:-harness/parcial3-harness-estudiantes}
(cd "$HARNESS" && $PY -m airline_data.generate_p3 --seed "$SEED" --out ../../ref)
for f in routes_ref:routes route_category_history:route_category_history holidays_ref:holidays; do
  src=${f%%:*}; dst=${f##*:}
  tr -d '\r' < "ref/$src.csv" > "ref/$src.lf.csv"
  aws s3 cp "ref/$src.lf.csv" "s3://$BUCKET/ref/$dst/$src.csv"
  rm "ref/$src.lf.csv"
done

aws glue get-database --name "$ATHENA_DB" >/dev/null 2>&1 || \
  aws glue create-database --database-input "{\"Name\": \"$ATHENA_DB\", \"Description\": \"Parcial 3 star schema\"}"

WG_CONF="ResultConfiguration={OutputLocation=s3://$BUCKET/athena-results/},EnforceWorkGroupConfiguration=false,PublishCloudWatchMetricsEnabled=false,BytesScannedCutoffPerQuery=1000000000"
if aws athena get-work-group --work-group "$WORKGROUP" >/dev/null 2>&1; then
  aws athena update-work-group --work-group "$WORKGROUP" --configuration-updates \
    "ResultConfigurationUpdates={OutputLocation=s3://$BUCKET/athena-results/},EnforceWorkGroupConfiguration=false,BytesScannedCutoffPerQuery=1000000000"
else
  aws athena create-work-group --name "$WORKGROUP" --configuration "$WG_CONF"
fi
aws athena get-work-group --work-group "$WORKGROUP" --query 'WorkGroup.Configuration.BytesScannedCutoffPerQuery'
echo "OK: s3://$BUCKET, glue db $ATHENA_DB, workgroup $WORKGROUP"

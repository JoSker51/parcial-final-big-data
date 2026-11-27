#!/usr/bin/env bash
# Crea el stream mínimo (R11): modo aprovisionado, 1 shard, retención por defecto (24 h), sin EFO.
# Un shard aprovisionado se cobra por cada hora que existe: crearlo al empezar a trabajar y borrarlo
# con infra/stream_delete.sh al terminar.
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/env.sh
if aws kinesis describe-stream-summary --stream-name "$STREAM" >/dev/null 2>&1; then
  echo "stream $STREAM already exists"
else
  aws kinesis create-stream --stream-name "$STREAM" --shard-count 1 --stream-mode-details StreamMode=PROVISIONED
  aws kinesis wait stream-exists --stream-name "$STREAM"
fi
aws kinesis describe-stream-summary --stream-name "$STREAM" \
  --query 'StreamDescriptionSummary.[StreamStatus,StreamModeDetails.StreamMode,OpenShardCount,RetentionPeriodHours,ConsumerCount]'
# El consumidor guarda el checkpoint del stream anterior: al recrear el stream hay que olvidarlo,
# y reiniciar el consumidor para que lea desde TRIM_HORIZON del stream nuevo.
IID=$(aws ec2 describe-instances --filters "Name=tag:app,Values=$APP_TAG" "Name=instance-state-name,Values=running" \
      --query 'Reservations[0].Instances[0].InstanceId' --output text 2>/dev/null || true)
if [[ -n "$IID" && "$IID" != "None" ]]; then
  aws ssm send-command --instance-ids "$IID" --document-name AWS-RunShellScript \
    --parameters 'commands=["sudo -u postgres psql -d airline -c \"TRUNCATE consumer_checkpoint\"","systemctl restart airline-consumer"]' \
    --query 'Command.CommandId' --output text
fi

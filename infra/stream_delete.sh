#!/usr/bin/env bash
# Borra el stream al terminar de trabajar: deja de cobrar el shard (0,015 USD/h).
# Los eventos ya están en la landing zone de S3, así que la estrella no pierde nada.
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/env.sh
aws kinesis delete-stream --stream-name "$STREAM" --enforce-consumer-deletion
aws kinesis wait stream-not-exists --stream-name "$STREAM"
echo "stream $STREAM deleted"

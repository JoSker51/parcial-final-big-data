#!/usr/bin/env bash
# Redespliega el código en la EC2 existente por SSM (sin SSH ni puertos extra).
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/env.sh
bash infra/package.sh
IID=$(aws ec2 describe-instances --filters "Name=tag:app,Values=$APP_TAG" "Name=instance-state-name,Values=running" \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)
CID=$(aws ssm send-command --instance-ids "$IID" --document-name AWS-RunShellScript \
      --parameters "commands=[\"aws s3 cp s3://$BUCKET/deploy/ec2_install.sh /root/ec2_install.sh\",\"bash /root/ec2_install.sh $BUCKET $STREAM $ATHENA_DB $WORKGROUP\"]" \
      --query Command.CommandId --output text)
aws ssm wait command-executed --command-id "$CID" --instance-id "$IID" || true
aws ssm get-command-invocation --command-id "$CID" --instance-id "$IID" \
  --query '[Status,StandardOutputContent,StandardErrorContent]' --output text | tail -20

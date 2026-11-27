#!/usr/bin/env bash
# Empaqueta backend + consumer y los sube a s3://$BUCKET/deploy/ (de ahí los toma la EC2).
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/env.sh >/dev/null
mkdir -p build && tar --exclude=__pycache__ -czf build/app.tar.gz backend consumer
aws s3 cp build/app.tar.gz "s3://$BUCKET/deploy/app.tar.gz" --quiet
aws s3 cp infra/ec2_install.sh "s3://$BUCKET/deploy/ec2_install.sh" --quiet
echo "uploaded app.tar.gz"

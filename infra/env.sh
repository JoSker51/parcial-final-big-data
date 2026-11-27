# Variables compartidas por los scripts de infra (se cargan con `source infra/env.sh`).
export AWS_REGION=${AWS_REGION:-us-east-1}
export AWS_DEFAULT_REGION=$AWS_REGION
export ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export BUCKET=${BUCKET:-airline-p3-$ACCOUNT_ID}
export STREAM=${STREAM:-airline-events}
export ATHENA_DB=${ATHENA_DB:-airline_star}
export WORKGROUP=${WORKGROUP:-airline-p3}
export SEED=${SEED:-190}
export APP_TAG=airline-p3
echo "account=$ACCOUNT_ID bucket=$BUCKET stream=$STREAM db=$ATHENA_DB workgroup=$WORKGROUP"

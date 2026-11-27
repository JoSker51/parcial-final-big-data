#!/usr/bin/env bash
# Crea (una vez) la EC2 t3.small del backend con Elastic IP, security group en el puerto 8000 y el
# perfil LabInstanceProfile (sin claves en disco). La instalación la hace infra/ec2_install.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/env.sh

bash infra/package.sh

VPC=$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
SG=$(aws ec2 describe-security-groups --filters Name=group-name,Values=$APP_TAG-sg Name=vpc-id,Values=$VPC \
     --query 'SecurityGroups[0].GroupId' --output text)
if [[ "$SG" == "None" ]]; then
  SG=$(aws ec2 create-security-group --group-name $APP_TAG-sg --description "airline API 8000" --vpc-id $VPC \
       --query GroupId --output text)
  aws ec2 authorize-security-group-ingress --group-id $SG --protocol tcp --port 8000 --cidr 0.0.0.0/0
fi

IID=$(aws ec2 describe-instances --filters "Name=tag:app,Values=$APP_TAG" "Name=instance-state-name,Values=pending,running,stopped" \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [[ "$IID" == "None" ]]; then
  AMI=$(aws ec2 describe-images --owners amazon --filters "Name=name,Values=al2023-ami-2023*-x86_64" \
        --query 'sort_by(Images,&CreationDate)[-1].ImageId' --output text)
  mkdir -p build; cat > build/userdata.sh <<EOF
#!/bin/bash
aws s3 cp s3://$BUCKET/deploy/ec2_install.sh /root/ec2_install.sh
bash /root/ec2_install.sh $BUCKET $STREAM $ATHENA_DB $WORKGROUP > /var/log/airline-install.log 2>&1
EOF
  IID=$(aws ec2 run-instances --image-id $AMI --instance-type t3.small --security-group-ids $SG \
        --iam-instance-profile Name=LabInstanceProfile --user-data file://build/userdata.sh \
        --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":8,"VolumeType":"gp3"}}]' \
        --tag-specifications "ResourceType=instance,Tags=[{Key=app,Value=$APP_TAG},{Key=Name,Value=$APP_TAG-backend}]" \
        --query 'Instances[0].InstanceId' --output text)
  aws ec2 wait instance-running --instance-ids $IID
fi

EIP=$(aws ec2 describe-addresses --filters "Name=tag:app,Values=$APP_TAG" --query 'Addresses[0].AllocationId' --output text)
if [[ "$EIP" == "None" ]]; then
  EIP=$(aws ec2 allocate-address --domain vpc \
        --tag-specifications "ResourceType=elastic-ip,Tags=[{Key=app,Value=$APP_TAG}]" --query AllocationId --output text)
fi
aws ec2 associate-address --instance-id $IID --allocation-id $EIP >/dev/null
IP=$(aws ec2 describe-addresses --allocation-ids $EIP --query 'Addresses[0].PublicIp' --output text)
echo "instance $IID  url http://$IP:8000"

#!/usr/bin/env bash
# Corre DENTRO de la EC2 (como root): primera instalación desde user-data y cada redespliegue por SSM.
# Uso: ec2_install.sh <bucket> <stream> <athena_db> <workgroup>
set -euxo pipefail
BUCKET=$1; STREAM=$2; ATHENA_DB=$3; WORKGROUP=$4
APP=/opt/airline

# --- PostgreSQL 15 local (solo escucha en localhost), solo la primera vez
if ! command -v psql >/dev/null || [ ! -f /var/lib/pgsql/data/PG_VERSION ]; then
  dnf install -y postgresql15-server python3.11 python3.11-pip
  postgresql-setup --initdb
  sed -i -E 's/^(host\s+all\s+all\s+(127\.0\.0\.1\/32|::1\/128)\s+)\S+/\1scram-sha-256/' /var/lib/pgsql/data/pg_hba.conf
  systemctl enable --now postgresql
  sudo -u postgres psql -c "CREATE ROLE airline LOGIN PASSWORD 'airline'"
  sudo -u postgres psql -c "CREATE DATABASE airline OWNER airline"
fi

# --- código
mkdir -p $APP
aws s3 cp "s3://$BUCKET/deploy/app.tar.gz" /tmp/app.tar.gz
rm -rf $APP/backend $APP/consumer
tar -xzf /tmp/app.tar.gz -C $APP
[ -d $APP/venv ] || python3.11 -m venv $APP/venv
$APP/venv/bin/pip install -q -r $APP/backend/requirements.txt

cat > /etc/airline.env <<EOF
DATABASE_URL=postgresql://airline:airline@127.0.0.1:5432/airline
AWS_REGION=us-east-1
AWS_DEFAULT_REGION=us-east-1
KINESIS_STREAM=$STREAM
BUCKET=$BUCKET
ATHENA_DATABASE=$ATHENA_DB
ATHENA_WORKGROUP=$WORKGROUP
EOF

cat > /etc/systemd/system/airline-api.service <<'EOF'
[Unit]
Description=Airline API (FastAPI)
After=network-online.target postgresql.service
Requires=postgresql.service
[Service]
EnvironmentFile=/etc/airline.env
WorkingDirectory=/opt/airline/backend
ExecStart=/opt/airline/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --no-access-log
Restart=always
RestartSec=2
[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/airline-consumer.service <<'EOF'
[Unit]
Description=Airline Kinesis consumer (live view + S3 landing zone)
After=network-online.target postgresql.service airline-api.service
Requires=postgresql.service
[Service]
EnvironmentFile=/etc/airline.env
WorkingDirectory=/opt/airline/consumer
ExecStart=/opt/airline/venv/bin/python consumer.py
Restart=always
RestartSec=5
TimeoutStopSec=30
[Install]
WantedBy=multi-user.target
EOF

# Micro-lotes: cada 10 minutos se refresca la estrella, solo si llegaron eventos nuevos a S3.
cat > /etc/systemd/system/airline-star-refresh.service <<'EOF'
[Unit]
Description=Refresh star schema if the landing zone has new events
[Service]
Type=oneshot
ExecStart=/usr/bin/curl -sf -X POST "http://127.0.0.1:8000/admin/refresh-star?if_new=true"
EOF
cat > /etc/systemd/system/airline-star-refresh.timer <<'EOF'
[Unit]
Description=Star schema micro-batch every 10 minutes
[Timer]
OnBootSec=5min
OnUnitActiveSec=10min
[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now airline-star-refresh.timer
systemctl enable airline-api airline-consumer
systemctl restart airline-api
sleep 4                                   # the API creates the schema on startup
systemctl restart airline-consumer
curl -sf http://127.0.0.1:8000/health

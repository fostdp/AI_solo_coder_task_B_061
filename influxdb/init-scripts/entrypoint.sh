#!/bin/bash
set -e

echo "Waiting for InfluxDB to be ready..."
until influx ping 2>/dev/null; do
  sleep 2
done
echo "InfluxDB is ready."

python3 /docker-entrypoint-initdb.d/init.py

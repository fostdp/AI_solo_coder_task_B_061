#!/usr/bin/env python3
import influxdb_client
from influxdb_client import BucketsApi
from influxdb_client.domain import BucketRetentionRules

INFLUX_URL = "http://localhost:8086"
INFLUX_TOKEN = "wind-monitor-admin-token"
INFLUX_ORG = "wind-farm"

def init_influxdb():
    client = influxdb_client.InfluxDBClient(
        url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG
    )
    buckets_api = client.buckets_api()

    sensor_bucket = buckets_api.find_bucket_by_name("sensor_data")
    if not sensor_bucket:
        retention = BucketRetentionRules(type="expire", every_seconds=7776000)
        buckets_api.create_bucket(
            bucket_name="sensor_data",
            org=INFLUX_ORG,
            retention_rules=retention,
        )
        print("Created bucket: sensor_data")
    else:
        print("Bucket already exists: sensor_data")

    alert_bucket = buckets_api.find_bucket_by_name("alerts")
    if not alert_bucket:
        retention = BucketRetentionRules(type="expire", every_seconds=157680000)
        buckets_api.create_bucket(
            bucket_name="alerts",
            org=INFLUX_ORG,
        )
        print("Created bucket: alerts")
    else:
        print("Bucket already exists: alerts")

    health_bucket = buckets_api.find_bucket_by_name("health_scores")
    if not health_bucket:
        retention = BucketRetentionRules(type="expire", every_seconds=157680000)
        buckets_api.create_bucket(
            bucket_name="health_scores",
            org=INFLUX_ORG,
        )
        print("Created bucket: health_scores")
    else:
        print("Bucket already exists: health_scores")

    workorder_bucket = buckets_api.find_bucket_by_name("work_orders")
    if not workorder_bucket:
        buckets_api.create_bucket(
            bucket_name="work_orders",
            org=INFLUX_ORG,
        )
        print("Created bucket: work_orders")
    else:
        print("Bucket already exists: work_orders")

    client.close()
    print("InfluxDB initialization complete.")


if __name__ == "__main__":
    init_influxdb()

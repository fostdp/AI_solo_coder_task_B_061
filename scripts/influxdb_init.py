from influxdb_client import InfluxDBClient, Point, TaskCreateRequest
from influxdb_client.client.write_api import SYNCHRONOUS
from datetime import datetime, timedelta
import sys
import os

INFLUXDB_URL = os.getenv("INFLUXDB_URL", "http://influxdb:8086")
INFLUXDB_TOKEN = os.getenv("INFLUXDB_TOKEN", "my-super-secret-admin-token")
INFLUXDB_ORG = os.getenv("INFLUXDB_ORG", "wind-farm")
INFLUXDB_BUCKET = os.getenv("INFLUXDB_BUCKET", "gearbox-data")
INFLUXDB_BUCKET_DOWNSAMPLED_1H = "gearbox-data-1h"
INFLUXDB_BUCKET_DOWNSAMPLED_1D = "gearbox-data-1d"

def init_influxdb():
    client = InfluxDBClient(url=INFLUXDB_URL, token=INFLUXDB_TOKEN, org=INFLUXDB_ORG)
    buckets_api = client.buckets_api()
    org_api = client.organizations_api()
    tasks_api = client.tasks_api()

    try:
        orgs = org_api.find_organizations()
        org_id = orgs[0].id if orgs else None
    except Exception:
        org_id = None

    existing = [b.name for b in buckets_api.find_buckets().buckets]

    if INFLUXDB_BUCKET not in existing:
        print(f"创建主Bucket: {INFLUXDB_BUCKET}")
        buckets_api.create_bucket(
            bucket_name=INFLUXDB_BUCKET,
            org=INFLUXDB_ORG,
            retention_rules=[{"type": "expire", "everySeconds": 30 * 24 * 3600}]
        )
    else:
        print(f"Bucket {INFLUXDB_BUCKET} 已存在")

    if INFLUXDB_BUCKET_DOWNSAMPLED_1H not in existing:
        print(f"创建降采样Bucket(1h): {INFLUXDB_BUCKET_DOWNSAMPLED_1H}")
        buckets_api.create_bucket(
            bucket_name=INFLUXDB_BUCKET_DOWNSAMPLED_1H,
            org=INFLUXDB_ORG,
            retention_rules=[{"type": "expire", "everySeconds": 90 * 24 * 3600}]
        )

    if INFLUXDB_BUCKET_DOWNSAMPLED_1D not in existing:
        print(f"创建降采样Bucket(1d): {INFLUXDB_BUCKET_DOWNSAMPLED_1D}")
        buckets_api.create_bucket(
            bucket_name=INFLUXDB_BUCKET_DOWNSAMPLED_1D,
            org=INFLUXDB_ORG,
            retention_rules=[{"type": "expire", "everySeconds": 365 * 24 * 3600}]
        )

    if org_id:
        _create_downsample_tasks(tasks_api, org_id)

    client.close()
    print("InfluxDB初始化完成")

def _create_downsample_tasks(tasks_api, org_id):
    flux_1h = f'''
from(bucket: "{INFLUXDB_BUCKET}")
  |> range(start: -1h)
  |> filter(fn: (r) => r["_measurement"] == "gearbox_oil")
  |> aggregateWindow(every: 1h, fn: mean, createEmpty: false)
  |> to(bucket: "{INFLUXDB_BUCKET_DOWNSAMPLED_1H}", org: "{INFLUXDB_ORG}")
'''
    flux_1d = f'''
from(bucket: "{INFLUXDB_BUCKET_DOWNSAMPLED_1H}")
  |> range(start: -1d)
  |> filter(fn: (r) => r["_measurement"] == "gearbox_oil")
  |> aggregateWindow(every: 1d, fn: mean, createEmpty: false)
  |> to(bucket: "{INFLUXDB_BUCKET_DOWNSAMPLED_1D}", org: "{INFLUXDB_ORG")
'''

    try:
        tasks_api.create_task(
            TaskCreateRequest(
                name="downsample-1h",
                org_id=org_id,
                flux=flux_1h,
                every="1h",
                status="active"
            )
        )
        print("降采样任务(1h)已创建")
    except Exception as e:
        print(f"降采样任务(1h)创建失败（可能已存在）: {e}")

    try:
        tasks_api.create_task(
            TaskCreateRequest(
                name="downsample-1d",
                org_id=org_id,
                flux=flux_1d,
                every="1d",
                status="active"
            )
        )
        print("降采样任务(1d)已创建")
    except Exception as e:
        print(f"降采样任务(1d)创建失败（可能已存在）: {e}")

if __name__ == "__main__":
    print("=== InfluxDB 初始化 ===")
    init_influxdb()

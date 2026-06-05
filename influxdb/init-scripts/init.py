from influxdb_client import InfluxDBClient, BucketsApi, TasksApi
from influxdb_client.domain import BucketRetentionRules, TaskCreateRequest, TaskStatusType

INFLUX_URL = "http://localhost:8086"
INFLUX_TOKEN = "wind-monitor-admin-token"
INFLUX_ORG = "wind-farm"

client = InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG)
buckets_api = client.buckets_api()
tasks_api = client.tasks_api()
org_id = client.organizations_api().find_organizations(org=INFLUX_ORG)[0].id

buckets = {
    "sensor_data": 2592000,
    "health_scores": 157680000,
    "alerts": 157680000,
    "work_orders": 157680000,
    "sensor_data_downsampled": 157680000,
}

for name, retention in buckets.items():
    existing = buckets_api.find_bucket_by_name(name)
    if not existing:
        retention_rules = BucketRetentionRules(type="expire", every_seconds=retention)
        buckets_api.create_bucket(bucket_name=name, org=INFLUX_ORG, retention_rules=retention_rules)
        print(f"Created bucket: {name} (retention: {retention}s)")
    else:
        print(f"Bucket exists: {name}")

downsample_flux = '''
from(bucket: "sensor_data")
  |> range(start: -task.every)
  |> filter(fn: (r) => r["_measurement"] == "gearbox_sensor")
  |> aggregateWindow(every: 5m, fn: mean, createEmpty: false)
  |> to(bucket: "sensor_data_downsampled", org: "wind-farm")
'''

existing_tasks = tasks_api.find_tasks_by_org(org=INFLUX_ORG)
task_name = "sensor-downsample-5m"
if not any(t.name == task_name for t in existing_tasks):
    task = TaskCreateRequest(
        name=task_name,
        org_id=org_id,
        flux=downsample_flux,
        status=TaskStatusType.ACTIVE,
        every="5m",
    )
    tasks_api.create_task(task_create_request=task)
    print(f"Created downsample task: {task_name}")
else:
    print(f"Task exists: {task_name}")

client.close()
print("InfluxDB initialization complete.")

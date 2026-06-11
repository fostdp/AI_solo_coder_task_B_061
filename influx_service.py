import influxdb_client
from influxdb_client.client.write_api import SYNCHRONOUS
from datetime import datetime, timedelta
import config

_client = None
_write_api = None
_query_api = None


def get_client():
    global _client
    if _client is None:
        _client = influxdb_client.InfluxDBClient(
            url=config.INFLUX_URL(),
            token=config.INFLUX_TOKEN(),
            org=config.INFLUX_ORG(),
        )
    return _client


def get_write_api():
    global _write_api
    if _write_api is None:
        _write_api = get_client().write_api(write_options=SYNCHRONOUS)
    return _write_api


def get_query_api():
    global _query_api
    if _query_api is None:
        _query_api = get_client().query_api()
    return _query_api


def write_sensor_data(reading: dict):
    point = (
        influxdb_client.Point("gearbox_sensor")
        .tag("turbine_id", reading["turbine_id"])
        .tag("sensor_id", reading["sensor_id"])
        .field("oil_temperature", float(reading["oil_temperature"]))
        .field("moisture_content", float(reading["moisture_content"]))
        .field("ferromagnetic_particles", float(reading["ferromagnetic_particles"]))
        .field("viscosity", float(reading["viscosity"]))
        .field("acid_value", float(reading["acid_value"]))
    )
    if reading.get("timestamp"):
        point = point.time(reading["timestamp"])
    else:
        point = point.time(datetime.utcnow())
    get_write_api().write(bucket=config.INFLUX_BUCKET_SENSOR(), record=point)


def write_health_score(turbine_id: str, score: float, ferrous_contrib: float, acid_contrib: float, vibration_contrib: float = 0.0):
    point = (
        influxdb_client.Point("health_score")
        .tag("turbine_id", turbine_id)
        .field("score", score)
        .field("ferromagnetic_contribution", ferrous_contrib)
        .field("acid_contribution", acid_contrib)
        .field("vibration_contribution", vibration_contrib)
        .time(datetime.utcnow())
    )
    get_write_api().write(bucket=config.INFLUX_BUCKET_HEALTH(), record=point)


def write_alert(turbine_id: str, level: int, alert_type: str, message: str, parameter: str, value: float, threshold: float):
    point = (
        influxdb_client.Point("alert")
        .tag("turbine_id", turbine_id)
        .tag("level", str(level))
        .tag("alert_type", alert_type)
        .field("message", message)
        .field("parameter", parameter)
        .field("value", value)
        .field("threshold", threshold)
        .time(datetime.utcnow())
    )
    get_write_api().write(bucket=config.INFLUX_BUCKET_ALERTS(), record=point)


def write_work_order(turbine_id: str, order_id: str, health_score: float, reason: str, spare_parts: list, priority: str):
    point = (
        influxdb_client.Point("work_order")
        .tag("turbine_id", turbine_id)
        .tag("order_id", order_id)
        .tag("priority", priority)
        .tag("status", "pending")
        .field("health_score", health_score)
        .field("reason", reason)
        .field("spare_parts", ",".join(spare_parts))
        .time(datetime.utcnow())
    )
    get_write_api().write(bucket=config.INFLUX_BUCKET_WORKORDERS(), record=point)


def query_sensor_history(turbine_id: str, days: int = 7) -> list:
    query = '''
    from(bucket: "{}")
      |> range(start: -{}d)
      |> filter(fn: (r) => r["_measurement"] == "gearbox_sensor")
      |> filter(fn: (r) => r["turbine_id"] == "{}")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    '''.format(config.INFLUX_BUCKET_SENSOR(), days, turbine_id)
    tables = get_query_api().query(query, org=config.INFLUX_ORG())
    results = []
    for table in tables:
        for record in table.records:
            results.append({
                "time": record.get_time().isoformat() if record.get_time() else None,
                "oil_temperature": record.values.get("oil_temperature"),
                "moisture_content": record.values.get("moisture_content"),
                "ferromagnetic_particles": record.values.get("ferromagnetic_particles"),
                "viscosity": record.values.get("viscosity"),
                "acid_value": record.values.get("acid_value"),
            })
    return results


def query_health_history(turbine_id: str, days: int = 7) -> list:
    query = '''
    from(bucket: "{}")
      |> range(start: -{}d)
      |> filter(fn: (r) => r["_measurement"] == "health_score")
      |> filter(fn: (r) => r["turbine_id"] == "{}")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    '''.format(config.INFLUX_BUCKET_HEALTH(), days, turbine_id)
    tables = get_query_api().query(query, org=config.INFLUX_ORG())
    results = []
    for table in tables:
        for record in table.records:
            results.append({
                "time": record.get_time().isoformat() if record.get_time() else None,
                "score": record.values.get("score"),
                "ferromagnetic_contribution": record.values.get("ferromagnetic_contribution"),
                "acid_contribution": record.values.get("acid_contribution"),
            })
    return results


def query_latest_health_scores() -> dict:
    query = '''
    from(bucket: "{}")
      |> range(start: -1h)
      |> filter(fn: (r) => r["_measurement"] == "health_score")
      |> filter(fn: (r) => r["_field"] == "score")
      |> last()
    '''.format(config.INFLUX_BUCKET_HEALTH())
    tables = get_query_api().query(query, org=config.INFLUX_ORG())
    scores = {}
    for table in tables:
        for record in table.records:
            tid = record.values.get("turbine_id")
            scores[tid] = record.get_value()
    return scores


def query_latest_sensor_readings() -> dict:
    query = '''
    from(bucket: "{}")
      |> range(start: -5m)
      |> filter(fn: (r) => r["_measurement"] == "gearbox_sensor")
      |> pivot(rowKey:["_time","turbine_id"], columnKey: ["_field"], valueColumn: "_value")
      |> group(columns: ["turbine_id"])
      |> last()
    '''.format(config.INFLUX_BUCKET_SENSOR())
    tables = get_query_api().query(query, org=config.INFLUX_ORG())
    readings = {}
    for table in tables:
        for record in table.records:
            tid = record.values.get("turbine_id")
            readings[tid] = {
                "oil_temperature": record.values.get("oil_temperature"),
                "moisture_content": record.values.get("moisture_content"),
                "ferromagnetic_particles": record.values.get("ferromagnetic_particles"),
                "viscosity": record.values.get("viscosity"),
                "acid_value": record.values.get("acid_value"),
                "time": record.get_time().isoformat() if record.get_time() else None,
            }
    return readings


def query_work_orders(status: str = "pending") -> list:
    query = '''
    from(bucket: "{}")
      |> range(start: -30d)
      |> filter(fn: (r) => r["_measurement"] == "work_order")
      |> filter(fn: (r) => r["status"] == "{}")
      |> pivot(rowKey:["_time","turbine_id"], columnKey: ["_field"], valueColumn: "_value")
    '''.format(config.INFLUX_BUCKET_WORKORDERS(), status)
    tables = get_query_api().query(query, org=config.INFLUX_ORG())
    results = []
    for table in tables:
        for record in table.records:
            results.append({
                "turbine_id": record.values.get("turbine_id"),
                "order_id": record.values.get("order_id"),
                "health_score": record.values.get("health_score"),
                "reason": record.values.get("reason"),
                "spare_parts": record.values.get("spare_parts", "").split(",") if record.values.get("spare_parts") else [],
                "priority": record.values.get("priority"),
                "status": record.values.get("status"),
                "time": record.get_time().isoformat() if record.get_time() else None,
            })
    return results


def query_alerts_recent(hours: int = 24) -> list:
    query = '''
    from(bucket: "{}")
      |> range(start: -{}h)
      |> filter(fn: (r) => r["_measurement"] == "alert")
      |> pivot(rowKey:["_time","turbine_id"], columnKey: ["_field"], valueColumn: "_value")
    '''.format(config.INFLUX_BUCKET_ALERTS(), hours)
    tables = get_query_api().query(query, org=config.INFLUX_ORG())
    results = []
    for table in tables:
        for record in table.records:
            results.append({
                "turbine_id": record.values.get("turbine_id"),
                "level": record.values.get("level"),
                "alert_type": record.values.get("alert_type"),
                "message": record.values.get("message"),
                "parameter": record.values.get("parameter"),
                "value": record.values.get("value"),
                "threshold": record.values.get("threshold"),
                "time": record.get_time().isoformat() if record.get_time() else None,
            })
    return results


def write_vibration_data(reading: dict):
    point = (
        influxdb_client.Point("vibration_sensor")
        .tag("turbine_id", reading["turbine_id"])
        .tag("sensor_id", reading.get("sensor_id", "V01"))
        .field("vibration_rms", float(reading.get("vibration_rms", 0)))
        .field("peak_amplitude", float(reading.get("peak_amplitude", 0)))
        .field("kurtosis", float(reading.get("kurtosis", 0)))
        .field("crest_factor", float(reading.get("crest_factor", 0)))
        .field("dominant_frequency", float(reading.get("dominant_frequency", 0)))
        .field("gear_mesh_amplitude", float(reading.get("gear_mesh_amplitude", 0)))
        .field("bpfo_amplitude", float(reading.get("bpfo_amplitude", 0)))
        .field("bpfi_amplitude", float(reading.get("bpfi_amplitude", 0)))
        .field("bsf_amplitude", float(reading.get("bsf_amplitude", 0)))
        .field("ftf_amplitude", float(reading.get("ftf_amplitude", 0)))
    )
    if reading.get("timestamp"):
        point = point.time(reading["timestamp"])
    else:
        point = point.time(datetime.utcnow())
    get_write_api().write(bucket=config.INFLUX_BUCKET_VIBRATION(), record=point)


def query_latest_vibration_readings() -> dict:
    try:
        query = '''
        from(bucket: "{}")
          |> range(start: -5m)
          |> filter(fn: (r) => r["_measurement"] == "vibration_sensor")
          |> pivot(rowKey:["_time","turbine_id"], columnKey: ["_field"], valueColumn: "_value")
          |> group(columns: ["turbine_id"])
          |> last()
        '''.format(config.INFLUX_BUCKET_VIBRATION())
        tables = get_query_api().query(query, org=config.INFLUX_ORG())
        readings = {}
        for table in tables:
            for record in table.records:
                tid = record.values.get("turbine_id")
                readings[tid] = {
                    "vibration_rms": record.values.get("vibration_rms", 0),
                    "peak_amplitude": record.values.get("peak_amplitude", 0),
                    "kurtosis": record.values.get("kurtosis", 0),
                    "crest_factor": record.values.get("crest_factor", 0),
                    "dominant_frequency": record.values.get("dominant_frequency", 0),
                    "gear_mesh_amplitude": record.values.get("gear_mesh_amplitude", 0),
                    "bpfo_amplitude": record.values.get("bpfo_amplitude", 0),
                    "bpfi_amplitude": record.values.get("bpfi_amplitude", 0),
                    "bsf_amplitude": record.values.get("bsf_amplitude", 0),
                    "ftf_amplitude": record.values.get("ftf_amplitude", 0),
                    "time": record.get_time().isoformat() if record.get_time() else None,
                }
        return readings
    except Exception:
        return {}


def query_vibration_history(turbine_id: str, days: int = 7) -> list:
    try:
        query = '''
        from(bucket: "{}")
          |> range(start: -{}d)
          |> filter(fn: (r) => r["_measurement"] == "vibration_sensor")
          |> filter(fn: (r) => r["turbine_id"] == "{}")
          |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
        '''.format(config.INFLUX_BUCKET_VIBRATION(), days, turbine_id)
        tables = get_query_api().query(query, org=config.INFLUX_ORG())
        results = []
        for table in tables:
            for record in table.records:
                results.append({
                    "time": record.get_time().isoformat() if record.get_time() else None,
                    "vibration_rms": record.values.get("vibration_rms"),
                    "peak_amplitude": record.values.get("peak_amplitude"),
                    "kurtosis": record.values.get("kurtosis"),
                    "gear_mesh_amplitude": record.values.get("gear_mesh_amplitude"),
                    "bpfo_amplitude": record.values.get("bpfo_amplitude"),
                    "bpfi_amplitude": record.values.get("bpfi_amplitude"),
                })
        return results
    except Exception:
        return []


def write_purchase_request(pr_id: str, part_number: str, part_name: str,
                           quantity: int, turbine_id: str, order_id: str, eta_days: int = None):
    point = (
        influxdb_client.Point("purchase_request")
        .tag("request_id", pr_id)
        .tag("turbine_id", turbine_id)
        .tag("order_id", order_id)
        .tag("part_number", part_number)
        .tag("status", "submitted")
        .field("part_name", part_name)
        .field("quantity", quantity)
        .field("eta_days", eta_days or 0)
        .time(datetime.utcnow())
    )
    get_write_api().write(bucket=config.INFLUX_BUCKET_PURCHASE_REQUESTS(), record=point)

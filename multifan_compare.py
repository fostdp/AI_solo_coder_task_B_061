import asyncio
import threading
from datetime import datetime
from collections import defaultdict
import config
import influx_service
import health_evaluator

_PRECOMPUTE_CACHE: dict[str, dict] = {}
_PRECOMPUTE_CACHE_TTL = 60
_PRECOMPUTE_LAST_REFRESH: dict[str, float] = {}
_PRECOMPUTE_LOCK = threading.Lock()

_CACHE_TABLE: dict[str, dict] = {}
_CACHE_TABLE_TTL = 120


def _refresh_turbine_cache(turbine_id: str, days: int = 7) -> dict:
    now_ts = datetime.utcnow().timestamp()
    cache_key = f"{turbine_id}_{days}"
    with _PRECOMPUTE_LOCK:
        if cache_key in _PRECOMPUTE_CACHE:
            last = _PRECOMPUTE_LAST_REFRESH.get(cache_key, 0)
            if now_ts - last < _PRECOMPUTE_CACHE_TTL:
                return _PRECOMPUTE_CACHE[cache_key]

    health_data = influx_service.query_health_history(turbine_id, days)
    sensor_data = influx_service.query_sensor_history(turbine_id, days)
    metadata = config.get_turbine_metadata(turbine_id)
    model = config.get_turbine_model(turbine_id)

    aggregated = _aggregate_turbine_data(turbine_id, health_data, sensor_data)

    entry = {
        "turbine_id": turbine_id,
        "model": model,
        "install_year": metadata.get("install_year", 2020),
        "operating_hours": metadata.get("operating_hours", 20000),
        "health_history": health_data,
        "sensor_history": sensor_data,
        "aggregated": aggregated,
    }

    with _PRECOMPUTE_LOCK:
        _PRECOMPUTE_CACHE[cache_key] = entry
        _PRECOMPUTE_LAST_REFRESH[cache_key] = now_ts

    return entry


def _aggregate_turbine_data(turbine_id: str, health_data: list, sensor_data: list) -> dict:
    scores = [d.get("score", 100) for d in health_data if d.get("score") is not None]
    avg_score = sum(scores) / len(scores) if scores else 100.0
    min_score = min(scores) if scores else 100.0
    max_score = max(scores) if scores else 100.0
    latest_score = scores[-1] if scores else 100.0

    viscosity_vals = [d.get("viscosity") for d in sensor_data if d.get("viscosity") is not None]
    acid_vals = [d.get("acid_value") for d in sensor_data if d.get("acid_value") is not None]
    ferrous_vals = [d.get("ferromagnetic_particles") for d in sensor_data if d.get("ferromagnetic_particles") is not None]

    avg_visc = sum(viscosity_vals) / len(viscosity_vals) if viscosity_vals else None
    avg_acid = sum(acid_vals) / len(acid_vals) if acid_vals else None
    avg_ferrous = sum(ferrous_vals) / len(ferrous_vals) if ferrous_vals else None

    return {
        "avg_health_score": round(avg_score, 2),
        "min_health_score": round(min_score, 2),
        "max_health_score": round(max_score, 2),
        "latest_health_score": round(latest_score, 2),
        "avg_viscosity": round(avg_visc, 2) if avg_visc is not None else None,
        "avg_acid_value": round(avg_acid, 2) if avg_acid is not None else None,
        "avg_ferromagnetic_particles": round(avg_ferrous, 2) if avg_ferrous is not None else None,
        "health_data_points": len(scores),
        "sensor_data_points": len(sensor_data),
    }


def refresh_cache_table(turbine_ids: list = None, days: int = 7) -> dict:
    if turbine_ids is None:
        turbine_ids = [f"T{i:03d}" for i in range(1, config.NUM_TURBINES() + 1)]

    now_ts = datetime.utcnow().timestamp()
    results = {}
    for tid in turbine_ids:
        cache_key = f"{tid}_{days}"
        with _PRECOMPUTE_LOCK:
            if cache_key in _CACHE_TABLE:
                last = _CACHE_TABLE[cache_key].get("_cached_at", 0)
                if now_ts - last < _CACHE_TABLE_TTL:
                    results[tid] = _CACHE_TABLE[cache_key]
                    continue

        entry = _refresh_turbine_cache(tid, days)
        entry["_cached_at"] = now_ts
        with _PRECOMPUTE_LOCK:
            _CACHE_TABLE[cache_key] = entry
        results[tid] = entry

    return results


def compare_turbines(turbine_ids: list, days: int = 7) -> dict:
    if len(turbine_ids) > 20:
        turbine_ids = turbine_ids[:20]

    results = []
    for tid in turbine_ids:
        entry = _refresh_turbine_cache(tid, days)
        results.append({
            "turbine_id": entry["turbine_id"],
            "model": entry["model"],
            "install_year": entry["install_year"],
            "operating_hours": entry["operating_hours"],
            "health_history": entry["health_history"],
            "sensor_history": entry["sensor_history"],
            "aggregated": entry.get("aggregated", {}),
        })

    return {"turbines": results, "days": days}


def get_grouped_stats(turbine_ids: list, group_by: str = "none", days: int = 7) -> dict:
    entries = {}
    for tid in turbine_ids:
        entries[tid] = _refresh_turbine_cache(tid, days)

    groups: dict[str, list] = defaultdict(list)
    for tid, entry in entries.items():
        if group_by == "model":
            key = entry.get("model", "default")
        elif group_by == "install_year":
            key = str(entry.get("install_year", 2020))
        elif group_by == "status":
            score = entry.get("aggregated", {}).get("latest_health_score", 100)
            key = "healthy" if score > 80 else ("warning" if score >= 50 else "critical")
        elif group_by == "operating_hours":
            hours = entry.get("operating_hours", 20000)
            if hours < 20000:
                key = "0-20k"
            elif hours < 30000:
                key = "20k-30k"
            else:
                key = "30k+"
        else:
            key = "all"
        groups[key].append({
            "turbine_id": tid,
            "model": entry.get("model", "default"),
            "install_year": entry.get("install_year", 2020),
            "operating_hours": entry.get("operating_hours", 20000),
            "aggregated": entry.get("aggregated", {}),
        })

    group_stats = {}
    for group_name, members in groups.items():
        scores = [m["aggregated"].get("avg_health_score", 100) for m in members]
        group_stats[group_name] = {
            "count": len(members),
            "avg_health_score": round(sum(scores) / len(scores), 2) if scores else 100.0,
            "members": members,
        }

    return {"groups": group_stats, "group_by": group_by}


def invalidate_cache(turbine_id: str = None):
    with _PRECOMPUTE_LOCK:
        if turbine_id is None:
            _PRECOMPUTE_CACHE.clear()
            _PRECOMPUTE_LAST_REFRESH.clear()
            _CACHE_TABLE.clear()
        else:
            keys_to_remove = [k for k in _PRECOMPUTE_CACHE if k.startswith(f"{turbine_id}_")]
            for k in keys_to_remove:
                del _PRECOMPUTE_CACHE[k]
                _PRECOMPUTE_LAST_REFRESH.pop(k, None)
            keys_to_remove = [k for k in _CACHE_TABLE if k.startswith(f"{turbine_id}_")]
            for k in keys_to_remove:
                del _CACHE_TABLE[k]

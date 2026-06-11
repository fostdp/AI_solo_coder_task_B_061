import numpy as np
from datetime import datetime, timedelta
import config
import influx_service

_CACHE = {}
_CACHE_TTL = 300

_SMOOTH_HISTORY = {}
_SMOOTH_ALPHA = 0.3
_SMOOTH_MAX_HISTORY = 10


def _moving_average(values: list, window: int = 5) -> list:
    if len(values) < window:
        return list(values)
    arr = np.array(values, dtype=float)
    kernel = np.ones(window) / window
    smoothed = np.convolve(arr, kernel, mode='same')
    for i in range(window // 2):
        w = i + 1
        smoothed[i] = np.mean(arr[:w * 2])
        smoothed[-(i + 1)] = np.mean(arr[-(w * 2):])
    return smoothed.tolist()


def _fit_exponential(values: list, time_points: list) -> dict:
    if len(values) < 2:
        return {"a": None, "b": None, "r_squared": 0.0, "se_ln_b": None}
    y = np.array(values, dtype=float)
    t = np.array(time_points, dtype=float)
    positive_mask = y > 0
    if positive_mask.sum() < 2:
        return {"a": None, "b": None, "r_squared": 0.0, "se_ln_b": None}
    y_pos = y[positive_mask]
    t_pos = t[positive_mask]
    log_y = np.log(y_pos)
    n = len(t_pos)
    t_mean = np.mean(t_pos)
    log_y_mean = np.mean(log_y)
    ss_tt = np.sum((t_pos - t_mean) ** 2)
    if ss_tt == 0:
        return {"a": None, "b": None, "r_squared": 0.0, "se_ln_b": None}
    b = np.sum((t_pos - t_mean) * (log_y - log_y_mean)) / ss_tt
    ln_a = log_y_mean - b * t_mean
    a = np.exp(ln_a)
    y_pred = a * np.exp(b * t_pos)
    ss_res = np.sum((y_pos - y_pred) ** 2)
    ss_tot = np.sum((y_pos - np.mean(y_pos)) ** 2)
    r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0

    residuals = log_y - (ln_a + b * t_pos)
    mse = np.sum(residuals ** 2) / max(1, n - 2)
    se_ln_b = float(np.sqrt(mse / ss_tt)) if ss_tt > 0 else None

    return {"a": float(a), "b": float(b), "r_squared": float(r_squared), "se_ln_b": se_ln_b}


def _compute_confidence_interval(fit_result: dict, current_index: float, threshold: float, growing: bool) -> dict:
    a = fit_result.get("a")
    b = fit_result.get("b")
    se_ln_b = fit_result.get("se_ln_b")
    if a is None or b is None or a <= 0 or se_ln_b is None or se_ln_b == 0:
        return {"remaining_lower": None, "remaining_upper": None}
    if growing and b <= 0:
        return {"remaining_lower": None, "remaining_upper": None}
    if not growing and b >= 0:
        return {"remaining_lower": None, "remaining_upper": None}

    ln_threshold = np.log(threshold)
    ln_a = np.log(a)
    z = 1.96
    b_upper = b + z * se_ln_b
    b_lower = b - z * se_ln_b

    ci = {}
    if growing:
        if b_upper > 0:
            idx_upper = (ln_threshold - ln_a) / b_upper
            ci["remaining_upper"] = max(0, idx_upper - current_index)
        else:
            ci["remaining_upper"] = None
        if b_lower > 0:
            idx_lower = (ln_threshold - ln_a) / b_lower
            ci["remaining_lower"] = max(0, idx_lower - current_index)
        else:
            ci["remaining_lower"] = None
    else:
        if b_lower < 0:
            idx_lower = (ln_threshold - ln_a) / b_lower
            ci["remaining_lower"] = max(0, idx_lower - current_index)
        else:
            ci["remaining_lower"] = None
        if b_upper < 0:
            idx_upper = (ln_threshold - ln_a) / b_upper
            ci["remaining_upper"] = max(0, idx_upper - current_index)
        else:
            ci["remaining_upper"] = None

    if ci.get("remaining_lower") is not None and ci.get("remaining_upper") is not None:
        if ci["remaining_lower"] > ci["remaining_upper"]:
            ci["remaining_lower"], ci["remaining_upper"] = ci["remaining_upper"], ci["remaining_lower"]
    return ci


def _smooth_prediction(turbine_id: str, key: str, new_value: float) -> float:
    hist_key = f"{turbine_id}_{key}"
    if hist_key not in _SMOOTH_HISTORY:
        _SMOOTH_HISTORY[hist_key] = []
    history = _SMOOTH_HISTORY[hist_key]
    history.append(new_value)
    if len(history) > _SMOOTH_MAX_HISTORY:
        history.pop(0)
    if len(history) == 1:
        return new_value
    weights = np.array([_SMOOTH_ALPHA * (1 - _SMOOTH_ALPHA) ** i for i in range(len(history))])
    weights = weights[::-1]
    weights /= weights.sum()
    return float(np.average(history, weights=weights))


def _predict_remaining_days(fit_result: dict, current_index: float, threshold: float, growing: bool) -> float:
    a = fit_result.get("a")
    b = fit_result.get("b")
    if a is None or b is None or a <= 0:
        return float("inf")
    if growing:
        if b <= 0:
            return float("inf")
        threshold_index = (np.log(threshold) - np.log(a)) / b
    else:
        if b >= 0:
            return float("inf")
        threshold_index = (np.log(threshold) - np.log(a)) / b
    remaining = threshold_index - current_index
    return max(0, float(remaining))


def predict_remaining_life(turbine_id: str, days: int = 30) -> dict:
    cache_key = f"{turbine_id}_{days}"
    now_ts = datetime.utcnow().timestamp()
    if cache_key in _CACHE:
        cached_time, cached_result = _CACHE[cache_key]
        if now_ts - cached_time < _CACHE_TTL:
            return cached_result

    min_points = config.LIFE_PREDICTION_MIN_POINTS()
    history = influx_service.query_sensor_history(turbine_id, days)

    if len(history) < min_points:
        result = {
            "turbine_id": turbine_id,
            "remaining_days": None,
            "viscosity_remaining_days": None,
            "acid_remaining_days": None,
            "suggested_oil_change_date": None,
            "confidence": "insufficient_data",
            "viscosity_trend_coeff": None,
            "acid_trend_coeff": None,
            "prediction_curve_viscosity": None,
            "prediction_curve_acid": None,
            "remaining_days_lower": None,
            "remaining_days_upper": None,
            "smoothed": False,
            "timestamp": datetime.utcnow().isoformat(),
        }
        _CACHE[cache_key] = (now_ts, result)
        return result

    viscosity_vals = []
    acid_vals = []
    for i, d in enumerate(history):
        v = d.get("viscosity")
        a_val = d.get("acid_value")
        if v is not None:
            viscosity_vals.append(v)
        if a_val is not None:
            acid_vals.append(a_val)

    visc_smooth = _moving_average(viscosity_vals, window=min(5, max(2, len(viscosity_vals) // 5)))
    acid_smooth = _moving_average(acid_vals, window=min(5, max(2, len(acid_vals) // 5)))

    visc_critical = config.LIFE_PREDICTION_VISCOSITY_CRITICAL()
    acid_critical = config.LIFE_PREDICTION_ACID_CRITICAL()

    visc_fit = _fit_exponential(visc_smooth, list(range(len(visc_smooth))))
    acid_fit = _fit_exponential(acid_smooth, list(range(len(acid_smooth))))

    visc_remaining_raw = _predict_remaining_days(visc_fit, len(visc_smooth), visc_critical, growing=False)
    acid_remaining_raw = _predict_remaining_days(acid_fit, len(acid_smooth), acid_critical, growing=True)

    visc_remaining = _smooth_prediction(turbine_id, "visc_remaining", visc_remaining_raw)
    acid_remaining = _smooth_prediction(turbine_id, "acid_remaining", acid_remaining_raw)

    if visc_remaining == float("inf") and acid_remaining == float("inf"):
        remaining_days_raw = config.LIFE_PREDICTION_HORIZON()
    else:
        remaining_days_raw = min(visc_remaining, acid_remaining)
        remaining_days_raw = min(remaining_days_raw, config.LIFE_PREDICTION_HORIZON())

    remaining_days = _smooth_prediction(turbine_id, "remaining_days", remaining_days_raw)

    visc_ci = _compute_confidence_interval(visc_fit, len(visc_smooth), visc_critical, growing=False)
    acid_ci = _compute_confidence_interval(acid_fit, len(acid_smooth), acid_critical, growing=True)

    ci_lower = None
    ci_upper = None
    if visc_ci.get("remaining_lower") is not None and acid_ci.get("remaining_lower") is not None:
        ci_lower = min(visc_ci["remaining_lower"], acid_ci["remaining_lower"])
    elif visc_ci.get("remaining_lower") is not None:
        ci_lower = visc_ci["remaining_lower"]
    elif acid_ci.get("remaining_lower") is not None:
        ci_lower = acid_ci["remaining_lower"]

    if visc_ci.get("remaining_upper") is not None and acid_ci.get("remaining_upper") is not None:
        ci_upper = min(visc_ci["remaining_upper"], acid_ci["remaining_upper"])
    elif visc_ci.get("remaining_upper") is not None:
        ci_upper = visc_ci["remaining_upper"]
    elif acid_ci.get("remaining_upper") is not None:
        ci_upper = acid_ci["remaining_upper"]

    if ci_lower is not None:
        ci_lower = min(ci_lower, config.LIFE_PREDICTION_HORIZON())
    if ci_upper is not None:
        ci_upper = min(ci_upper, config.LIFE_PREDICTION_HORIZON())

    visc_r2 = visc_fit.get("r_squared", 0)
    acid_r2 = acid_fit.get("r_squared", 0)
    avg_r2 = (visc_r2 + acid_r2) / 2
    if avg_r2 >= config.LIFE_PREDICTION_CONFIDENCE():
        confidence = "high"
    elif avg_r2 >= 0.4:
        confidence = "medium"
    else:
        confidence = "low"

    suggested_date = None
    if remaining_days != float("inf"):
        suggested_date = (datetime.utcnow() + timedelta(days=remaining_days)).strftime("%Y-%m-%d")

    pred_curve_visc = _generate_prediction_curve(visc_fit, len(visc_smooth), visc_critical, growing=False)
    pred_curve_acid = _generate_prediction_curve(acid_fit, len(acid_smooth), acid_critical, growing=True)

    result = {
        "turbine_id": turbine_id,
        "remaining_days": round(remaining_days, 1) if remaining_days != float("inf") else None,
        "viscosity_remaining_days": round(visc_remaining, 1) if visc_remaining != float("inf") else None,
        "acid_remaining_days": round(acid_remaining, 1) if acid_remaining != float("inf") else None,
        "suggested_oil_change_date": suggested_date,
        "confidence": confidence,
        "viscosity_trend_coeff": round(visc_fit["b"], 6) if visc_fit["b"] is not None else None,
        "acid_trend_coeff": round(acid_fit["b"], 6) if acid_fit["b"] is not None else None,
        "prediction_curve_viscosity": pred_curve_visc,
        "prediction_curve_acid": pred_curve_acid,
        "remaining_days_lower": round(ci_lower, 1) if ci_lower is not None else None,
        "remaining_days_upper": round(ci_upper, 1) if ci_upper is not None else None,
        "smoothed": True,
        "timestamp": datetime.utcnow().isoformat(),
    }

    _CACHE[cache_key] = (now_ts, result)
    return result


def _generate_prediction_curve(fit_result: dict, current_len: int, threshold: float, growing: bool) -> list:
    a = fit_result.get("a")
    b = fit_result.get("b")
    if a is None or b is None or a <= 0:
        return []
    curve = []
    horizon = config.LIFE_PREDICTION_HORIZON()
    for day in range(0, horizon + 1, max(1, horizon // 60)):
        t = current_len + day
        val = a * np.exp(b * t)
        val = max(0, float(val))
        curve.append({"day": day, "value": round(val, 2)})
        if growing and val > threshold:
            break
        if not growing and val < threshold:
            break
    return curve

import pytest
import numpy as np
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta

import life_predictor


class TestFitExponential:

    def test_perfect_exponential_fit(self):
        a_true, b_true = 300.0, -0.01
        t = list(range(50))
        values = [a_true * np.exp(b_true * ti) for ti in t]
        result = life_predictor._fit_exponential(values, t)
        assert result["a"] is not None
        assert result["b"] is not None
        assert abs(result["a"] - a_true) / a_true < 0.05
        assert abs(result["b"] - b_true) / abs(b_true) < 0.05
        assert result["r_squared"] > 0.95

    def test_growing_exponential_fit(self):
        a_true, b_true = 0.5, 0.03
        t = list(range(50))
        values = [a_true * np.exp(b_true * ti) for ti in t]
        result = life_predictor._fit_exponential(values, t)
        assert result["a"] is not None
        assert result["b"] is not None
        assert abs(result["a"] - a_true) / a_true < 0.05
        assert abs(result["b"] - b_true) / b_true < 0.05
        assert result["r_squared"] > 0.95

    def test_noisy_data_r_squared(self):
        np.random.seed(42)
        a_true, b_true = 280.0, -0.005
        t = np.arange(100)
        noise = np.random.normal(0, 3, len(t))
        values = a_true * np.exp(b_true * t) + noise
        result = life_predictor._fit_exponential(values.tolist(), t.tolist())
        assert result["r_squared"] > 0.5

    def test_insufficient_data_returns_none(self):
        result = life_predictor._fit_exponential([300], [0])
        assert result["a"] is None
        assert result["b"] is None
        assert result["r_squared"] == 0.0

    def test_empty_data(self):
        result = life_predictor._fit_exponential([], [])
        assert result["a"] is None

    def test_zero_values(self):
        result = life_predictor._fit_exponential([0, 0, 0], [0, 1, 2])
        assert result["a"] is None

    def test_negative_values(self):
        result = life_predictor._fit_exponential([-1, -2, -3], [0, 1, 2])
        assert result["a"] is None

    def test_constant_values(self):
        result = life_predictor._fit_exponential([300, 300, 300], [0, 1, 2])
        assert result["a"] is not None
        assert abs(result["b"]) < 0.001

    def test_single_positive_rest_negative(self):
        result = life_predictor._fit_exponential([300, -1, -2], [0, 1, 2])
        assert result["a"] is None

    def test_linear_data_moderate_r_squared(self):
        t = list(range(50))
        values = [100 + 2 * ti for ti in t]
        result = life_predictor._fit_exponential(values, t)
        assert result["r_squared"] < 1.0


class TestPredictRemainingDays:

    def test_declining_viscosity(self):
        fit = {"a": 300.0, "b": -0.002}
        remaining = life_predictor._predict_remaining_days(fit, 50, 240.0, growing=False)
        assert remaining > 0
        assert remaining < 2000

    def test_growing_acid(self):
        fit = {"a": 0.5, "b": 0.03}
        remaining = life_predictor._predict_remaining_days(fit, 50, 2.5, growing=True)
        assert remaining > 0

    def test_no_decline_returns_inf(self):
        fit = {"a": 300.0, "b": 0.01}
        remaining = life_predictor._predict_remaining_days(fit, 50, 240.0, growing=False)
        assert remaining == float("inf")

    def test_no_growth_returns_inf(self):
        fit = {"a": 0.5, "b": -0.01}
        remaining = life_predictor._predict_remaining_days(fit, 50, 2.5, growing=True)
        assert remaining == float("inf")

    def test_none_coefficients(self):
        fit = {"a": None, "b": None}
        remaining = life_predictor._predict_remaining_days(fit, 50, 240.0, growing=False)
        assert remaining == float("inf")

    def test_zero_a_returns_inf(self):
        fit = {"a": 0, "b": -0.02}
        remaining = life_predictor._predict_remaining_days(fit, 50, 240.0, growing=False)
        assert remaining == float("inf")

    def test_already_past_threshold(self):
        fit = {"a": 200.0, "b": -0.02}
        remaining = life_predictor._predict_remaining_days(fit, 50, 240.0, growing=False)
        assert remaining == 0

    def test_predicted_vs_actual_deviation(self):
        a_true, b_true = 300.0, -0.008
        actual_crossing = (np.log(240.0) - np.log(a_true)) / b_true
        fit = {"a": a_true, "b": b_true}
        predicted = life_predictor._predict_remaining_days(fit, 0, 240.0, growing=False)
        deviation = abs(predicted - actual_crossing) / actual_crossing
        assert deviation < 0.01


class TestPredictRemainingLife:

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_insufficient_data_returns_none(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 10
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        mock_influx.query_sensor_history.return_value = [
            {"viscosity": 290, "acid_value": 0.8}
        ]
        life_predictor._CACHE.clear()
        result = life_predictor.predict_remaining_life("T001", 30)
        assert result["remaining_days"] is None
        assert result["confidence"] == "insufficient_data"

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_sufficient_data_returns_prediction(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        np.random.seed(42)
        history = []
        for i in range(30):
            visc = 300 * np.exp(-0.005 * i) + np.random.normal(0, 2)
            acid = 0.5 * np.exp(0.01 * i) + np.random.normal(0, 0.02)
            history.append({"viscosity": max(0, visc), "acid_value": max(0, acid)})
        mock_influx.query_sensor_history.return_value = history
        life_predictor._CACHE.clear()
        result = life_predictor.predict_remaining_life("T001", 30)
        assert result["remaining_days"] is not None
        assert result["remaining_days"] > 0
        assert result["suggested_oil_change_date"] is not None
        assert result["confidence"] in ("high", "medium", "low")

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_prediction_caching(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        mock_influx.query_sensor_history.return_value = [
            {"viscosity": 290, "acid_value": 0.8} for _ in range(10)
        ]
        life_predictor._CACHE.clear()
        r1 = life_predictor.predict_remaining_life("T001", 30)
        r2 = life_predictor.predict_remaining_life("T001", 30)
        assert r1["timestamp"] == r2["timestamp"]
        assert mock_influx.query_sensor_history.call_count == 1

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_different_degradation_rates(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        results = {}
        for rate_label, visc_rate, acid_rate, tid in [
            ("slow", -0.002, 0.005, "T_SLOW"),
            ("medium", -0.006, 0.012, "T_MED"),
            ("fast", -0.015, 0.03, "T_FAST"),
        ]:
            history = []
            for i in range(30):
                visc = 300 * np.exp(visc_rate * i)
                acid = 0.5 * np.exp(acid_rate * i)
                history.append({"viscosity": visc, "acid_value": acid})
            mock_influx.query_sensor_history.return_value = history
            life_predictor._CACHE.clear()
            result = life_predictor.predict_remaining_life(tid, 30)
            results[rate_label] = result["remaining_days"]
        assert results["fast"] is not None
        assert results["medium"] is not None
        assert results["slow"] is not None
        assert results["fast"] < results["medium"]

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_suggested_oil_change_date_format(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        history = []
        for i in range(20):
            visc = 300 * np.exp(-0.01 * i)
            acid = 0.5 * np.exp(0.02 * i)
            history.append({"viscosity": visc, "acid_value": acid})
        mock_influx.query_sensor_history.return_value = history
        life_predictor._CACHE.clear()
        result = life_predictor.predict_remaining_life("T001", 30)
        if result["suggested_oil_change_date"]:
            parsed = datetime.strptime(result["suggested_oil_change_date"], "%Y-%m-%d")
            assert parsed > datetime.utcnow() - timedelta(days=1)

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_prediction_curves_generated(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        history = []
        for i in range(20):
            visc = 300 * np.exp(-0.01 * i)
            acid = 0.5 * np.exp(0.02 * i)
            history.append({"viscosity": visc, "acid_value": acid})
        mock_influx.query_sensor_history.return_value = history
        life_predictor._CACHE.clear()
        result = life_predictor.predict_remaining_life("T001", 30)
        assert result["prediction_curve_viscosity"] is not None
        assert result["prediction_curve_acid"] is not None
        if result["prediction_curve_viscosity"]:
            assert len(result["prediction_curve_viscosity"]) > 0
            assert "day" in result["prediction_curve_viscosity"][0]
            assert "value" in result["prediction_curve_viscosity"][0]

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_stable_data_high_remaining(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        history = [
            {"viscosity": 295, "acid_value": 0.8} for _ in range(20)
        ]
        mock_influx.query_sensor_history.return_value = history
        life_predictor._CACHE.clear()
        result = life_predictor.predict_remaining_life("T001", 30)
        assert result["remaining_days"] is not None
        assert result["remaining_days"] >= 100

    @patch("life_predictor.influx_service")
    @patch("life_predictor.config")
    def test_missing_viscosity_fields(self, mock_config, mock_influx):
        mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
        mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
        mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
        mock_config.get_sensor_thresholds.return_value = {}
        history = [
            {"viscosity": None, "acid_value": 0.8 + i * 0.05} for i in range(20)
        ]
        mock_influx.query_sensor_history.return_value = history
        life_predictor._CACHE.clear()
        result = life_predictor.predict_remaining_life("T001", 30)
        assert result is not None


class TestGeneratePredictionCurve:

    @patch("life_predictor.config")
    def test_curve_generation_declining(self, mock_config):
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        fit = {"a": 300.0, "b": -0.01}
        curve = life_predictor._generate_prediction_curve(fit, 20, 240.0, growing=False)
        assert len(curve) > 0
        assert curve[0]["day"] == 0
        last_val = curve[-1]["value"]
        assert last_val < 300

    @patch("life_predictor.config")
    def test_curve_generation_growing(self, mock_config):
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        fit = {"a": 0.5, "b": 0.03}
        curve = life_predictor._generate_prediction_curve(fit, 20, 2.5, growing=True)
        assert len(curve) > 0
        last_val = curve[-1]["value"]
        assert last_val >= 2.5 or len(curve) <= 61

    @patch("life_predictor.config")
    def test_curve_none_fit(self, mock_config):
        mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
        fit = {"a": None, "b": None}
        curve = life_predictor._generate_prediction_curve(fit, 20, 240.0, growing=False)
        assert curve == []


class TestMovingAverage:

    def test_short_input_unchanged(self):
        values = [300, 295, 290]
        result = life_predictor._moving_average(values, window=5)
        assert len(result) == 3

    def test_smooths_noise(self):
        values = [300, 310, 290, 305, 295, 300, 280, 320, 290, 300]
        result = life_predictor._moving_average(values, window=5)
        assert len(result) == 10
        assert max(result) < max(values)
        assert min(result) > min(values)

    def test_empty_input(self):
        result = life_predictor._moving_average([], window=5)
        assert result == []

    def test_single_value(self):
        result = life_predictor._moving_average([300], window=5)
        assert result == [300.0]

    def test_window_larger_than_data(self):
        values = [300, 295]
        result = life_predictor._moving_average(values, window=5)
        assert len(result) == 2


class TestSmoothPrediction:

    def test_first_value_unchanged(self):
        life_predictor._SMOOTH_HISTORY.clear()
        result = life_predictor._smooth_prediction("T_S1", "key1", 100.0)
        assert result == 100.0

    def test_subsequent_values_converge(self):
        life_predictor._SMOOTH_HISTORY.clear()
        values = []
        for i in range(10):
            v = life_predictor._smooth_prediction("T_S2", "key2", 100.0)
            values.append(v)
        assert all(abs(v - 100.0) < 1.0 for v in values)

    def test_smooths_jump(self):
        life_predictor._SMOOTH_HISTORY.clear()
        v1 = life_predictor._smooth_prediction("T_S3", "key3", 100.0)
        v2 = life_predictor._smooth_prediction("T_S3", "key3", 50.0)
        assert abs(v2 - 100.0) < 50.0
        assert abs(v2 - 50.0) < 50.0

    def test_max_history_limit(self):
        life_predictor._SMOOTH_HISTORY.clear()
        for i in range(20):
            life_predictor._smooth_prediction("T_S4", "key4", float(i))
        hist_key = "T_S4_key4"
        assert len(life_predictor._SMOOTH_HISTORY[hist_key]) <= life_predictor._SMOOTH_MAX_HISTORY


class TestConfidenceInterval:

    def test_ci_with_good_fit(self):
        np.random.seed(42)
        a_true, b_true = 300.0, -0.01
        t = np.arange(50)
        values = a_true * np.exp(b_true * t) + np.random.normal(0, 1, len(t))
        fit = life_predictor._fit_exponential(values.tolist(), t.tolist())
        ci = life_predictor._compute_confidence_interval(fit, 50, 240.0, growing=False)
        assert ci["remaining_lower"] is not None or ci["remaining_upper"] is not None
        if ci["remaining_lower"] is not None and ci["remaining_upper"] is not None:
            assert ci["remaining_lower"] <= ci["remaining_upper"]

    def test_ci_none_coefficients(self):
        fit = {"a": None, "b": None, "se_ln_b": None}
        ci = life_predictor._compute_confidence_interval(fit, 50, 240.0, growing=False)
        assert ci["remaining_lower"] is None
        assert ci["remaining_upper"] is None

    def test_ci_zero_se_returns_point_estimate(self):
        fit = {"a": 300.0, "b": -0.01, "se_ln_b": 0}
        ci = life_predictor._compute_confidence_interval(fit, 50, 240.0, growing=False)
        assert ci["remaining_lower"] is None
        assert ci["remaining_upper"] is None

    def test_ci_growing_direction(self):
        fit = {"a": 0.5, "b": 0.03, "se_ln_b": 0.001}
        ci = life_predictor._compute_confidence_interval(fit, 50, 2.5, growing=True)
        if ci["remaining_lower"] is not None and ci["remaining_upper"] is not None:
            assert ci["remaining_lower"] <= ci["remaining_upper"]

    def test_ci_included_in_api_response(self):
        with patch("life_predictor.influx_service") as mock_influx, \
             patch("life_predictor.config") as mock_config:
            mock_config.LIFE_PREDICTION_MIN_POINTS.return_value = 5
            mock_config.LIFE_PREDICTION_HORIZON.return_value = 180
            mock_config.LIFE_PREDICTION_VISCOSITY_CRITICAL.return_value = 240.0
            mock_config.LIFE_PREDICTION_ACID_CRITICAL.return_value = 2.5
            mock_config.LIFE_PREDICTION_CONFIDENCE.return_value = 0.7
            mock_config.get_sensor_thresholds.return_value = {}
            history = []
            for i in range(30):
                visc = 300 * np.exp(-0.005 * i) + np.random.normal(0, 2)
                acid = 0.5 * np.exp(0.01 * i) + np.random.normal(0, 0.02)
                history.append({"viscosity": max(0, visc), "acid_value": max(0, acid)})
            mock_influx.query_sensor_history.return_value = history
            life_predictor._CACHE.clear()
            life_predictor._SMOOTH_HISTORY.clear()
            result = life_predictor.predict_remaining_life("T_CI", 30)
            assert "remaining_days_lower" in result
            assert "remaining_days_upper" in result
            assert "smoothed" in result
            assert result["smoothed"] is True

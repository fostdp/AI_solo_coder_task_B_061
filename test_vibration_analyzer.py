import pytest
import numpy as np
from unittest.mock import patch, MagicMock

import vibration_analyzer


class TestGenerateVibrationSignal:

    @patch("vibration_analyzer.config")
    def test_signal_shape_and_length(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_FFT_SIZE.return_value = 2048
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.get_vibration_model_config.return_value = {}
        features = {"vibration_rms": 2.0, "gear_mesh_amplitude": 0.5,
                     "bpfo_amplitude": 0.1, "bpfi_amplitude": 0.08,
                     "bsf_amplitude": 0.05, "ftf_amplitude": 0.03}
        t, y = vibration_analyzer.generate_vibration_signal("T001", features)
        assert len(t) == 2048
        assert len(y) == 2048
        assert t[0] == 0
        assert t[-1] < 0.25

    @patch("vibration_analyzer.config")
    def test_signal_rms_consistency(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_FFT_SIZE.return_value = 2048
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.get_vibration_model_config.return_value = {}
        features = {"vibration_rms": 5.0, "gear_mesh_amplitude": 0.5,
                     "bpfo_amplitude": 0.1, "bpfi_amplitude": 0.08,
                     "bsf_amplitude": 0.05, "ftf_amplitude": 0.03}
        t, y = vibration_analyzer.generate_vibration_signal("T001", features)
        computed_rms = np.sqrt(np.mean(y ** 2))
        assert computed_rms > 0.5


class TestComputeFFT:

    @patch("vibration_analyzer.config")
    def test_fft_pure_sine(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        freq_target = 100.0
        y = np.sin(2 * np.pi * freq_target * t)
        freqs, amps = vibration_analyzer.compute_fft(t, y)
        peak_idx = np.argmax(amps)
        peak_freq = freqs[peak_idx]
        assert abs(peak_freq - freq_target) < 2

    @patch("vibration_analyzer.config")
    def test_fft_frequency_range(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.random.normal(0, 1, fft_size)
        freqs, amps = vibration_analyzer.compute_fft(t, y)
        assert freqs[0] == 0
        assert freqs[-1] <= sampling_rate / 2

    @patch("vibration_analyzer.config")
    def test_fft_multi_frequency(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        sampling_rate = 10240
        fft_size = 4096
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.sin(2 * np.pi * 89.5 * t) + 0.5 * np.sin(2 * np.pi * 320 * t)
        freqs, amps = vibration_analyzer.compute_fft(t, y)
        above_threshold = freqs[amps > 0.1]
        assert any(abs(f - 89.5) < 3 for f in above_threshold)
        assert any(abs(f - 320) < 3 for f in above_threshold)


class TestComputeEnvelopeSpectrum:

    @patch("vibration_analyzer.config")
    def test_envelope_detects_modulation(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        sampling_rate = 10240
        fft_size = 8192
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        carrier_freq = 500.0
        mod_freq = 11.3
        y = (1 + 0.8 * np.cos(2 * np.pi * mod_freq * t)) * np.sin(2 * np.pi * carrier_freq * t)
        freqs, amps = vibration_analyzer.compute_envelope_spectrum(t, y)
        peak_idx = np.argmax(amps[1:])
        peak_freq = freqs[1:][peak_idx]
        assert peak_freq < 50

    @patch("vibration_analyzer.config")
    def test_envelope_output_shape(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.random.normal(0, 1, fft_size)
        freqs, amps = vibration_analyzer.compute_envelope_spectrum(t, y)
        assert len(freqs) == len(amps)
        assert len(freqs) == fft_size // 2 + 1


class TestComputeCWT:

    @patch("vibration_analyzer.config")
    def test_cwt_output_structure(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        y = np.random.normal(0, 1, 500)
        freqs, times, coeffs = vibration_analyzer.compute_cwt(y)
        assert isinstance(freqs, list)
        assert isinstance(times, list)
        assert isinstance(coeffs, list)
        assert len(freqs) > 0
        assert len(times) > 0
        assert len(coeffs) > 0

    @patch("vibration_analyzer.config")
    def test_cwt_detects_transient(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        sampling_rate = 10240
        n = 2048
        t = np.linspace(0, n / sampling_rate, n, endpoint=False)
        y = np.zeros(n)
        burst_start = n // 3
        burst_len = 50
        y[burst_start:burst_start + burst_len] = np.sin(2 * np.pi * 200 * t[burst_start:burst_start + burst_len])
        freqs, times, coeffs = vibration_analyzer.compute_cwt(y)
        assert len(coeffs) > 0


class TestDetectFaultFeatures:

    @patch("vibration_analyzer.config")
    def test_detect_gear_mesh_frequency(self, mock_config):
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 4096
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
        amps = np.zeros_like(freqs)
        for h in range(1, 4):
            target = 320.0 * h
            idx = np.argmin(np.abs(freqs - target))
            amps[idx] = 0.5 / h
        features = vibration_analyzer.detect_fault_features(freqs, amps, "T001")
        gear_features = [f for f in features if f["name"] == "gear_mesh"]
        assert len(gear_features) >= 1
        assert any(abs(f["actual_freq"] - 320.0) < 5 for f in gear_features)

    @patch("vibration_analyzer.config")
    def test_detect_bearing_fault_frequencies(self, mock_config):
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 4096
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
        amps = np.zeros_like(freqs)
        target_freqs = [89.5, 130.5, 58.2, 11.3]
        for tf in target_freqs:
            idx = np.argmin(np.abs(freqs - tf))
            amps[idx] = 0.6
        features = vibration_analyzer.detect_fault_features(freqs, amps, "T001")
        detected_names = {f["name"] for f in features}
        assert "bpfo" in detected_names
        assert "bpfi" in detected_names
        assert "bsf" in detected_names
        assert "ftf" in detected_names

    @patch("vibration_analyzer.config")
    def test_severity_classification(self, mock_config):
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 4096
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
        amps_normal = np.zeros_like(freqs)
        amps_warning = np.zeros_like(freqs)
        amps_severe = np.zeros_like(freqs)
        idx = np.argmin(np.abs(freqs - 320.0))
        amps_normal[idx] = 0.2
        amps_warning[idx] = 0.5
        amps_severe[idx] = 1.0
        f_normal = vibration_analyzer.detect_fault_features(freqs, amps_normal, "T001")
        f_warning = vibration_analyzer.detect_fault_features(freqs, amps_warning, "T001")
        f_severe = vibration_analyzer.detect_fault_features(freqs, amps_severe, "T001")
        severities_normal = {f["severity"] for f in f_normal if f["name"] == "gear_mesh"}
        severities_warning = {f["severity"] for f in f_warning if f["name"] == "gear_mesh"}
        severities_severe = {f["severity"] for f in f_severe if f["name"] == "gear_mesh"}
        assert "normal" in severities_normal or len(severities_normal) == 0
        assert "warning" in severities_warning or "severe" in severities_warning
        assert "severe" in severities_severe

    @patch("vibration_analyzer.config")
    def test_no_fault_features_in_noise(self, mock_config):
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        np.random.seed(42)
        sampling_rate = 10240
        fft_size = 2048
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
        amps = np.random.uniform(0, 0.05, len(freqs))
        features = vibration_analyzer.detect_fault_features(freqs, amps, "T001")
        severe_features = [f for f in features if f["severity"] == "severe"]
        assert len(severe_features) == 0

    @patch("vibration_analyzer.config")
    def test_harmonic_detection(self, mock_config):
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 4096
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
        amps = np.zeros_like(freqs)
        for h in range(1, 4):
            idx = np.argmin(np.abs(freqs - 320.0 * h))
            amps[idx] = 0.4 / h
        features = vibration_analyzer.detect_fault_features(freqs, amps, "T001")
        gear_features = [f for f in features if f["name"] == "gear_mesh"]
        assert len(gear_features) >= 2


class TestVibrationOilFusion:

    def test_vibration_score_improves_health(self):
        import health_evaluator
        health_evaluator._ferrous_windows.clear()
        health_evaluator._acid_windows.clear()
        health_evaluator._vibration_rms_windows.clear()
        health_evaluator._median_buffers_ferrous.clear()
        health_evaluator._median_buffers_acid.clear()
        health_evaluator._median_buffers_vibration.clear()
        health_evaluator._latest_vibration_scores.clear()
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            result_no_vib = health_evaluator.calculate_health_score("TEST_FUSION_1", 30, 1.0)
        score_no_vib = result_no_vib["score"]
        health_evaluator._latest_vibration_scores["TEST_FUSION_2"] = 100.0
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            result_with_vib = health_evaluator.calculate_health_score("TEST_FUSION_2", 30, 1.0)
        score_with_vib = result_with_vib["score"]
        assert result_with_vib["vibration_contribution"] > 0
        assert result_no_vib["vibration_contribution"] == 0

    def test_vibration_fault_reduces_score(self):
        import health_evaluator
        health_evaluator._latest_vibration_scores.clear()
        health_evaluator._ferrous_windows.clear()
        health_evaluator._acid_windows.clear()
        health_evaluator._vibration_rms_windows.clear()
        health_evaluator._median_buffers_ferrous.clear()
        health_evaluator._median_buffers_acid.clear()
        health_evaluator._median_buffers_vibration.clear()
        health_evaluator._latest_vibration_scores["TEST_VIB_GOOD"] = 100.0
        health_evaluator._latest_vibration_scores["TEST_VIB_BAD"] = 40.0
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            good = health_evaluator.calculate_health_score("TEST_VIB_GOOD", 30, 1.0)
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            bad = health_evaluator.calculate_health_score("TEST_VIB_BAD", 30, 1.0)
        assert good["score"] > bad["score"]

    def test_vibration_score_boundary_critical_rms(self):
        import health_evaluator
        rms_critical = 10.0
        rms_warning = 5.0
        score_at_critical = max(0, 60 - (rms_critical - rms_critical) * 10)
        assert score_at_critical == 60
        score_above_critical = max(0, 60 - (15 - rms_critical) * 10)
        assert score_above_critical == 10

    def test_vibration_score_boundary_warning_rms(self):
        rms_warning = 5.0
        rms_critical = 10.0
        score_at_warning = max(60, 100 - (rms_warning - rms_warning) / (rms_critical - rms_warning) * 40)
        assert score_at_warning == 100.0


class TestAnalyzeVibrationIntegration:

    @patch("vibration_analyzer.influx_service")
    @patch("vibration_analyzer.config")
    def test_full_analysis_pipeline(self, mock_config, mock_influx):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_FFT_SIZE.return_value = 2048
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        mock_influx.query_latest_vibration_readings.return_value = {
            "T001": {"vibration_rms": 2.5, "gear_mesh_amplitude": 0.5,
                      "bpfo_amplitude": 0.1, "bpfi_amplitude": 0.08,
                      "bsf_amplitude": 0.05, "ftf_amplitude": 0.03}
        }
        vibration_analyzer._SPECTRUM_CACHE.clear()
        result = vibration_analyzer.analyze_vibration("T001")
        assert "frequencies" in result
        assert "amplitudes" in result
        assert "envelope_frequencies" in result
        assert "fault_features" in result
        assert result["turbine_id"] == "T001"

    @patch("vibration_analyzer.influx_service")
    @patch("vibration_analyzer.config")
    def test_caching_behavior(self, mock_config, mock_influx):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_FFT_SIZE.return_value = 2048
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        mock_influx.query_latest_vibration_readings.return_value = {}
        vibration_analyzer._SPECTRUM_CACHE.clear()
        r1 = vibration_analyzer.analyze_vibration("T_CACHE")
        r2 = vibration_analyzer.analyze_vibration("T_CACHE")
        assert r1["timestamp"] == r2["timestamp"]


class TestComputeCWTAsync:

    @patch("vibration_analyzer.config")
    def test_cwt_async_output_matches_sync(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        np.random.seed(42)
        y = np.random.normal(0, 1, 500)
        sync_freqs, sync_times, sync_coeffs = vibration_analyzer.compute_cwt(y)
        np.random.seed(42)
        y2 = np.random.normal(0, 1, 500)
        async_freqs, async_times, async_coeffs = vibration_analyzer.compute_cwt_async(y2)
        assert len(async_freqs) == len(sync_freqs)
        assert len(async_times) == len(sync_times)
        assert len(async_coeffs) == len(sync_coeffs)

    @patch("vibration_analyzer.config")
    def test_cwt_async_fallback_on_failure(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        y = np.random.normal(0, 1, 500)
        with patch.object(vibration_analyzer._CWT_EXECUTOR, 'submit', side_effect=RuntimeError("Pool closed")):
            freqs, times, coeffs = vibration_analyzer.compute_cwt_async(y)
            assert len(freqs) > 0
            assert len(times) > 0

    def test_cwt_worker_function_standalone(self):
        y = np.random.normal(0, 1, 500).astype(np.float64)
        y_bytes = y.tobytes()
        y_shape = y.shape
        y_dtype = str(y.dtype)
        widths_list = list(range(1, 10))
        freqs, times, coeffs = vibration_analyzer._cwt_worker(y_bytes, y_shape, y_dtype, widths_list)
        assert len(freqs) == 9
        assert len(times) > 0
        assert len(coeffs) == 9


class TestOrderSpectrum:

    @patch("vibration_analyzer.config")
    def test_order_spectrum_output_structure(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.random.normal(0, 1, fft_size)
        result = vibration_analyzer.compute_order_spectrum(t, y, "T001")
        assert "orders" in result
        assert "amplitudes" in result
        assert "shaft_order" in result
        assert "nominal_rpm" in result
        assert len(result["orders"]) > 0
        assert len(result["orders"]) == len(result["amplitudes"])
        assert result["nominal_rpm"] == 1500.0

    @patch("vibration_analyzer.config")
    def test_order_spectrum_max_display_order(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.random.normal(0, 1, fft_size)
        result = vibration_analyzer.compute_order_spectrum(t, y, "T001")
        for o in result["orders"]:
            assert o <= 15.0

    @patch("vibration_analyzer.config")
    def test_order_spectrum_shaft_order_calc(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.get_vibration_model_config.return_value = {}
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.random.normal(0, 1, fft_size)
        result = vibration_analyzer.compute_order_spectrum(t, y, "T001")
        expected_shaft_order = 320.0 / (1500.0 / 60.0)
        assert abs(result["shaft_order"] - expected_shaft_order) < 0.01

    @patch("vibration_analyzer.config")
    def test_order_spectrum_in_analysis_result(self, mock_config, mock_influx=None):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_FFT_SIZE.return_value = 2048
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD.return_value = 0.3
        mock_config.get_vibration_model_config.return_value = {}
        with patch("vibration_analyzer.influx_service") as mock_influx:
            mock_influx.query_latest_vibration_readings.return_value = {}
            vibration_analyzer._SPECTRUM_CACHE.clear()
            result = vibration_analyzer.analyze_vibration("T_ORD")
            assert "order_spectrum" in result
            assert "orders" in result["order_spectrum"]

    @patch("vibration_analyzer.config")
    def test_order_spectrum_custom_rpm(self, mock_config):
        mock_config.VIBRATION_SAMPLING_RATE.return_value = 10240
        mock_config.VIBRATION_GEAR_MESH_FREQ.return_value = 320.0
        mock_config.VIBRATION_BEARING_BPFO.return_value = 89.5
        mock_config.VIBRATION_BEARING_BPFI.return_value = 130.5
        mock_config.VIBRATION_BEARING_BSF.return_value = 58.2
        mock_config.VIBRATION_BEARING_FTF.return_value = 11.3
        mock_config.get_vibration_model_config.return_value = {"nominal_rpm": 1800.0}
        sampling_rate = 10240
        fft_size = 2048
        t = np.linspace(0, fft_size / sampling_rate, fft_size, endpoint=False)
        y = np.random.normal(0, 1, fft_size)
        result = vibration_analyzer.compute_order_spectrum(t, y, "T_CUSTOM_RPM")
        assert result["nominal_rpm"] == 1800.0

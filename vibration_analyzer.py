import numpy as np
from scipy.signal import hilbert
from scipy.interpolate import interp1d
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
import config
import influx_service


def _ricker(points, a):
    A = 2 / (np.sqrt(3 * a) * (np.pi ** 0.25))
    wsq = a ** 2
    vec = np.arange(0, points) - (points - 1.0) / 2.0
    xsq = vec ** 2
    mod = 1 - xsq / wsq
    gauss = np.exp(-xsq / (2 * wsq))
    total = A * gauss * mod
    return total


def _cwt_manual(data, wavelet, widths):
    output = np.zeros((len(widths), len(data)), dtype=np.complex128)
    for i, width in enumerate(widths):
        w = wavelet(min(width * 2 + 1, len(data)), width)
        conv = np.convolve(data, w, mode='same')
        output[i, :] = conv
    return output


def _cwt_worker(y_bytes: bytes, y_shape: tuple, y_dtype: str, widths_list: list) -> tuple:
    y = np.frombuffer(y_bytes, dtype=np.dtype(y_dtype)).reshape(y_shape).copy()
    widths = np.array(widths_list)
    sampling_rate = config.VIBRATION_SAMPLING_RATE()
    max_freq = sampling_rate / 2
    cwt_coeffs = _cwt_manual(y, _ricker, widths)
    freqs = widths * sampling_rate / (2 * max_freq)
    times = np.linspace(0, len(y) / sampling_rate, len(y))
    step = max(1, len(y) // 100)
    times_sampled = times[::step].tolist()
    cwt_coefficients = np.abs(cwt_coeffs)
    coeffs_sampled = cwt_coefficients[:, ::step].tolist()
    return freqs.tolist(), times_sampled, coeffs_sampled


_CWT_EXECUTOR = ProcessPoolExecutor(max_workers=2)

_SPECTRUM_CACHE = {}
_SPECTRUM_CACHE_TTL = 120


def generate_vibration_signal(turbine_id: str, vibration_features: dict) -> tuple:
    vmc = config.get_vibration_model_config(turbine_id)
    sampling_rate = config.VIBRATION_SAMPLING_RATE()
    fft_size = config.VIBRATION_FFT_SIZE()

    gear_mesh_freq = vmc.get("gear_mesh_freq_hz", config.VIBRATION_GEAR_MESH_FREQ())
    bpfo = vmc.get("bearing_bpfo_hz", config.VIBRATION_BEARING_BPFO())
    bpfi = vmc.get("bearing_bpfi_hz", config.VIBRATION_BEARING_BPFI())
    bsf = vmc.get("bearing_bsf_hz", config.VIBRATION_BEARING_BSF())
    ftf = vmc.get("bearing_ftf_hz", config.VIBRATION_BEARING_FTF())

    duration = fft_size / sampling_rate
    t = np.linspace(0, duration, fft_size, endpoint=False)

    rms = vibration_features.get("vibration_rms", 2.0)
    gear_amp = vibration_features.get("gear_mesh_amplitude", 0.5)
    bpfo_amp = vibration_features.get("bpfo_amplitude", 0.1)
    bpfi_amp = vibration_features.get("bpfi_amplitude", 0.08)
    bsf_amp = vibration_features.get("bsf_amplitude", 0.05)
    ftf_amp = vibration_features.get("ftf_amplitude", 0.03)

    y = np.random.normal(0, rms * 0.3, len(t))
    y += gear_amp * np.sin(2 * np.pi * gear_mesh_freq * t)
    y += gear_amp * 0.3 * np.sin(2 * np.pi * gear_mesh_freq * 2 * t)
    y += gear_amp * 0.15 * np.sin(2 * np.pi * gear_mesh_freq * 3 * t)
    y += bpfo_amp * (1 + 0.5 * np.cos(2 * np.pi * ftf * t)) * np.sin(2 * np.pi * bpfo * t)
    y += bpfi_amp * (1 + 0.4 * np.cos(2 * np.pi * ftf * t)) * np.sin(2 * np.pi * bpfi * t)
    y += bsf_amp * np.sin(2 * np.pi * bsf * t)
    y += ftf_amp * np.sin(2 * np.pi * ftf * t)
    y += rms * 0.2 * np.random.normal(0, 1, len(t))

    return t, y


def compute_fft(t: np.ndarray, y: np.ndarray) -> tuple:
    sampling_rate = config.VIBRATION_SAMPLING_RATE()
    fft_size = len(y)
    window = np.hanning(fft_size)
    y_windowed = y * window
    fft_vals = np.fft.rfft(y_windowed)
    freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
    amplitudes = 2.0 / fft_size * np.abs(fft_vals)
    return freqs, amplitudes


def compute_envelope_spectrum(t: np.ndarray, y: np.ndarray) -> tuple:
    sampling_rate = config.VIBRATION_SAMPLING_RATE()
    analytic = hilbert(y)
    envelope = np.abs(analytic)
    fft_size = len(envelope)
    window = np.hanning(fft_size)
    envelope_windowed = envelope * window
    fft_vals = np.fft.rfft(envelope_windowed)
    freqs = np.fft.rfftfreq(fft_size, 1.0 / sampling_rate)
    amplitudes = 2.0 / fft_size * np.abs(fft_vals)
    return freqs, amplitudes


def compute_cwt(y: np.ndarray) -> tuple:
    sampling_rate = config.VIBRATION_SAMPLING_RATE()
    max_freq = sampling_rate / 2
    widths = np.arange(1, min(128, len(y) // 4))
    cwt_coeffs = _cwt_manual(y, _ricker, widths)
    freqs = widths * sampling_rate / (2 * max_freq)
    times = np.linspace(0, len(y) / sampling_rate, len(y))
    step = max(1, len(y) // 100)
    times_sampled = times[::step].tolist()
    cwt_coefficients = np.abs(cwt_coeffs)
    coeffs_sampled = cwt_coefficients[:, ::step].tolist()
    return freqs.tolist(), times_sampled, coeffs_sampled


def compute_cwt_async(y: np.ndarray) -> tuple:
    try:
        sampling_rate = config.VIBRATION_SAMPLING_RATE()
        max_freq = sampling_rate / 2
        widths = np.arange(1, min(128, len(y) // 4))
        y_bytes = y.astype(np.float64).tobytes()
        y_shape = y.shape
        y_dtype = str(y.dtype)
        widths_list = widths.tolist()

        future = _CWT_EXECUTOR.submit(
            _cwt_worker, y_bytes, y_shape, y_dtype, widths_list
        )
        freqs, times_sampled, coeffs_sampled = future.result(timeout=30)
        return freqs, times_sampled, coeffs_sampled
    except Exception as e:
        print(f"[vibration_analyzer] CWT worker process failed, falling back to sync: {e}")
        return compute_cwt(y)


def compute_order_spectrum(t: np.ndarray, y: np.ndarray, turbine_id: str) -> dict:
    vmc = config.get_vibration_model_config(turbine_id)
    sampling_rate = config.VIBRATION_SAMPLING_RATE()
    nominal_rpm = vmc.get("nominal_rpm", 1500.0)
    gear_mesh_freq = vmc.get("gear_mesh_freq_hz", config.VIBRATION_GEAR_MESH_FREQ())

    shaft_order = gear_mesh_freq / (nominal_rpm / 60.0) if nominal_rpm > 0 else 1.0

    n = len(t)
    rpm_variation = 0.05
    rpm_profile = nominal_rpm * (1 + rpm_variation * np.sin(2 * np.pi * 0.3 * t))
    inst_freq = rpm_profile / 60.0
    inst_phase = np.cumsum(inst_freq) / sampling_rate

    max_phase = inst_phase[-1]
    n_samples_resampled = min(n, 2048)
    uniform_phase = np.linspace(0, max_phase, n_samples_resampled)

    interp_func = interp1d(inst_phase, y, kind='linear', fill_value='extrapolate')
    y_resampled = interp_func(uniform_phase)

    fft_size = len(y_resampled)
    window = np.hanning(fft_size)
    y_windowed = y_resampled * window
    fft_vals = np.fft.rfft(y_windowed)
    amplitudes = 2.0 / fft_size * np.abs(fft_vals)

    rev_per_sample = 1.0 / n_samples_resampled
    orders = np.arange(len(amplitudes)) * rev_per_sample

    max_display_order = 15.0
    order_mask = orders <= max_display_order
    display_orders = orders[order_mask].tolist()
    display_amps = amplitudes[order_mask].tolist()

    return {
        "orders": [round(o, 4) for o in display_orders],
        "amplitudes": [round(a, 4) for a in display_amps],
        "shaft_order": round(shaft_order, 2),
        "nominal_rpm": nominal_rpm,
    }


def detect_fault_features(freqs: np.ndarray, amplitudes: np.ndarray, turbine_id: str) -> list:
    vmc = config.get_vibration_model_config(turbine_id)
    gear_mesh_freq = vmc.get("gear_mesh_freq_hz", config.VIBRATION_GEAR_MESH_FREQ())
    bpfo = vmc.get("bearing_bpfo_hz", config.VIBRATION_BEARING_BPFO())
    bpfi = vmc.get("bearing_bpfi_hz", config.VIBRATION_BEARING_BPFI())
    bsf = vmc.get("bearing_bsf_hz", config.VIBRATION_BEARING_BSF())
    ftf = vmc.get("bearing_ftf_hz", config.VIBRATION_BEARING_FTF())
    threshold = config.VIBRATION_FAULT_AMPLITUDE_THRESHOLD()

    features = []
    freq_resolution = freqs[1] - freqs[0] if len(freqs) > 1 else 1.0
    tolerance = max(freq_resolution * 2, 3.0)

    target_freqs = [
        {"name": "gear_mesh", "freq": gear_mesh_freq, "label": "齿轮啮合频率", "harmonics": 3},
        {"name": "bpfo", "freq": bpfo, "label": "外圈故障频率(BPFO)", "harmonics": 2},
        {"name": "bpfi", "freq": bpfi, "label": "内圈故障频率(BPFI)", "harmonics": 2},
        {"name": "bsf", "freq": bsf, "label": "滚动体故障频率(BSF)", "harmonics": 1},
        {"name": "ftf", "freq": ftf, "label": "保持架故障频率(FTF)", "harmonics": 1},
    ]

    for tf in target_freqs:
        for h in range(1, tf["harmonics"] + 1):
            target_f = tf["freq"] * h
            mask = np.abs(freqs - target_f) < tolerance
            if np.any(mask):
                peak_amp = float(np.max(amplitudes[mask]))
                peak_freq = float(freqs[mask][np.argmax(amplitudes[mask])])
                severity = "normal"
                if peak_amp > threshold * 2:
                    severity = "severe"
                elif peak_amp > threshold:
                    severity = "warning"
                harmonic_label = f" ×{h}" if h > 1 else ""
                features.append({
                    "name": tf["name"],
                    "label": f"{tf['label']}{harmonic_label}",
                    "target_freq": round(target_f, 2),
                    "actual_freq": round(peak_freq, 2),
                    "amplitude": round(peak_amp, 4),
                    "severity": severity,
                })

    return features


def analyze_vibration(turbine_id: str) -> dict:
    cache_key = turbine_id
    now_ts = datetime.utcnow().timestamp()
    if cache_key in _SPECTRUM_CACHE:
        cached_time, cached_result = _SPECTRUM_CACHE[cache_key]
        if now_ts - cached_time < _SPECTRUM_CACHE_TTL:
            return cached_result

    vmc = config.get_vibration_model_config(turbine_id)
    gear_mesh_freq = vmc.get("gear_mesh_freq_hz", config.VIBRATION_GEAR_MESH_FREQ())
    bpfo = vmc.get("bearing_bpfo_hz", config.VIBRATION_BEARING_BPFO())
    bpfi = vmc.get("bearing_bpfi_hz", config.VIBRATION_BEARING_BPFI())
    bsf = vmc.get("bearing_bsf_hz", config.VIBRATION_BEARING_BSF())
    ftf = vmc.get("bearing_ftf_hz", config.VIBRATION_BEARING_FTF())

    latest_vibration = influx_service.query_latest_vibration_readings()
    vib_features = latest_vibration.get(turbine_id, {})

    t, y = generate_vibration_signal(turbine_id, vib_features)
    freqs, amplitudes = compute_fft(t, y)
    env_freqs, env_amps = compute_envelope_spectrum(t, y)

    max_display_freq = 500.0
    freq_mask = freqs <= max_display_freq
    display_freqs = freqs[freq_mask].tolist()
    display_amps = amplitudes[freq_mask].tolist()

    env_freq_mask = env_freqs <= max_display_freq
    env_display_freqs = env_freqs[env_freq_mask].tolist()
    env_display_amps = env_amps[env_freq_mask].tolist()

    cwt_freqs, cwt_times, cwt_coeffs = compute_cwt_async(y)

    fault_features = detect_fault_features(freqs, amplitudes, turbine_id)

    order_spectrum = compute_order_spectrum(t, y, turbine_id)

    result = {
        "turbine_id": turbine_id,
        "frequencies": [round(f, 2) for f in display_freqs],
        "amplitudes": [round(a, 4) for a in display_amps],
        "envelope_frequencies": [round(f, 2) for f in env_display_freqs],
        "envelope_amplitudes": [round(a, 4) for a in env_display_amps],
        "cwt_frequencies": [round(f, 2) for f in cwt_freqs[:50]],
        "cwt_times": [round(t, 4) for t in cwt_times],
        "cwt_coefficients": [[round(v, 4) for v in row[:50]] for row in cwt_coeffs[:50]],
        "fault_features": fault_features,
        "order_spectrum": order_spectrum,
        "gear_mesh_freq": gear_mesh_freq,
        "bearing_bpfo": bpfo,
        "bearing_bpfi": bpfi,
        "bearing_bsf": bsf,
        "bearing_ftf": ftf,
        "timestamp": datetime.utcnow().isoformat(),
    }

    _SPECTRUM_CACHE[cache_key] = (now_ts, result)
    return result

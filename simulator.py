#!/usr/bin/env python3
import json
import time
import random
import math
import os
import paho.mqtt.client as mqtt
import argparse


class TurbineSimulator:
    NORMAL_RANGES = {
        "oil_temperature": (55.0, 65.0),
        "moisture_content": (50.0, 150.0),
        "ferromagnetic_particles": (10.0, 30.0),
        "viscosity": (280.0, 310.0),
        "acid_value": (0.5, 1.0),
    }

    ANOMALY_PROFILES = {
        "ferrous_spike": {
            "ferromagnetic_particles": (80.0, 150.0),
            "oil_temperature": (70.0, 85.0),
        },
        "acid_rise": {
            "acid_value": (2.5, 5.0),
            "oil_temperature": (72.0, 88.0),
            "viscosity": (240.0, 260.0),
        },
        "moisture_surge": {
            "moisture_content": (350.0, 600.0),
            "oil_temperature": (68.0, 80.0),
        },
        "viscosity_drop": {
            "viscosity": (180.0, 220.0),
            "acid_value": (1.5, 3.0),
        },
        "mixed": {
            "ferromagnetic_particles": (60.0, 120.0),
            "acid_value": (2.0, 4.0),
            "moisture_content": (250.0, 500.0),
            "oil_temperature": (75.0, 92.0),
        },
    }

    def __init__(self, turbine_id: int, degradation_rate: float = 0.0,
                 anomaly_type: str = None):
        self.turbine_id = f"T{turbine_id:03d}"
        self.degradation_rate = degradation_rate
        self.anomaly_type = anomaly_type
        self.tick = 0
        self._anomaly_active = False
        self._anomaly_start_tick = random.randint(5, 20)

        for param, (lo, hi) in self.NORMAL_RANGES.items():
            setattr(self, f"base_{param}", random.uniform(lo, hi))
            setattr(self, param, getattr(self, f"base_{param}"))

        self.base_vibration_rms = random.uniform(1.5, 3.5)
        self.vibration_rms = self.base_vibration_rms
        self.base_gear_mesh_amp = random.uniform(0.2, 0.8)
        self.gear_mesh_amp = self.base_gear_mesh_amp
        self.base_bpfo_amp = random.uniform(0.02, 0.15)
        self.bpfo_amp = self.base_bpfo_amp
        self.base_bpfi_amp = random.uniform(0.01, 0.10)
        self.bpfi_amp = self.base_bpfi_amp
        self.base_bsf_amp = random.uniform(0.01, 0.08)
        self.bsf_amp = self.base_bsf_amp
        self.base_ftf_amp = random.uniform(0.01, 0.05)
        self.ftf_amp = self.base_ftf_amp

    def next_reading(self) -> dict:
        self.tick += 1

        if self.anomaly_type and self.tick >= self._anomaly_start_tick:
            if not self._anomaly_active:
                self._anomaly_active = True
                self._apply_anomaly_profile()

        reading = {}
        for param, (lo, hi) in self.NORMAL_RANGES.items():
            base = getattr(self, f"base_{param}")
            val = base
            if param == "oil_temperature":
                val += 8 * math.sin(self.tick * 0.01) + random.gauss(0, 2)
            elif param == "moisture_content":
                val += 30 * math.sin(self.tick * 0.005) + random.gauss(0, 10)
            elif param == "ferromagnetic_particles":
                val += 5 * math.sin(self.tick * 0.008) + random.gauss(0, 3)
            elif param == "viscosity":
                val += 15 * math.sin(self.tick * 0.003) + random.gauss(0, 5)
            elif param == "acid_value":
                val += 0.2 * math.sin(self.tick * 0.006) + random.gauss(0, 0.05)

            val += self.degradation_rate * self.tick * self._rate_coeff(param)
            val = max(0, val)
            setattr(self, param, val)
            reading[param] = round(val, 2)

        return reading

    def _apply_anomaly_profile(self):
        profile = self.ANOMALY_PROFILES.get(self.anomaly_type, {})
        for param, (lo, hi) in profile.items():
            new_base = random.uniform(lo, hi)
            setattr(self, f"base_{param}", new_base)
            setattr(self, param, new_base)

    @staticmethod
    def _rate_coeff(param: str) -> float:
        return {
            "oil_temperature": 0.001,
            "moisture_content": 0.05,
            "ferromagnetic_particles": 0.08,
            "viscosity": 0.02,
            "acid_value": 0.005,
        }.get(param, 0.01)

    def next_vibration_reading(self) -> dict:
        vib_degradation = self.degradation_rate * self.tick * 0.005

        self.vibration_rms = self.base_vibration_rms + vib_degradation * 2
        self.vibration_rms += 0.3 * math.sin(self.tick * 0.007) + random.gauss(0, 0.2)
        self.vibration_rms = max(0.5, self.vibration_rms)

        self.gear_mesh_amp = self.base_gear_mesh_amp + vib_degradation * 0.5
        self.gear_mesh_amp += 0.05 * math.sin(self.tick * 0.009) + random.gauss(0, 0.02)
        self.gear_mesh_amp = max(0.05, self.gear_mesh_amp)

        self.bpfo_amp = self.base_bpfo_amp + vib_degradation * 0.3
        self.bpfo_amp += random.gauss(0, 0.01)
        self.bpfo_amp = max(0.01, self.bpfo_amp)

        self.bpfi_amp = self.base_bpfi_amp + vib_degradation * 0.2
        self.bpfi_amp += random.gauss(0, 0.008)
        self.bpfi_amp = max(0.005, self.bpfi_amp)

        self.bsf_amp = self.base_bsf_amp + vib_degradation * 0.15
        self.bsf_amp += random.gauss(0, 0.005)
        self.bsf_amp = max(0.005, self.bsf_amp)

        self.ftf_amp = self.base_ftf_amp + vib_degradation * 0.1
        self.ftf_amp += random.gauss(0, 0.003)
        self.ftf_amp = max(0.005, self.ftf_amp)

        peak = self.vibration_rms * random.uniform(2.5, 4.0)
        kurtosis = 3.0 + (self.vibration_rms - self.base_vibration_rms) * 0.5 + random.gauss(0, 0.3)
        crest = peak / self.vibration_rms if self.vibration_rms > 0 else 3.0

        if self.anomaly_type and self._anomaly_active:
            self.vibration_rms *= random.uniform(1.3, 2.0)
            self.gear_mesh_amp *= random.uniform(1.5, 3.0)
            self.bpfo_amp *= random.uniform(2.0, 5.0)
            self.bpfi_amp *= random.uniform(1.5, 3.0)
            kurtosis *= random.uniform(1.5, 2.5)

        return {
            "vibration_rms": round(self.vibration_rms, 3),
            "peak_amplitude": round(peak, 3),
            "kurtosis": round(kurtosis, 3),
            "crest_factor": round(crest, 3),
            "dominant_frequency": round(random.uniform(280, 350), 1),
            "gear_mesh_amplitude": round(self.gear_mesh_amp, 4),
            "bpfo_amplitude": round(self.bpfo_amp, 4),
            "bpfi_amplitude": round(self.bpfi_amp, 4),
            "bsf_amplitude": round(self.bsf_amp, 4),
            "ftf_amplitude": round(self.ftf_amp, 4),
        }


def main():
    parser = argparse.ArgumentParser(description="Wind Turbine MQTT Simulator")
    parser.add_argument("--broker", default=os.environ.get("MQTT_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
    parser.add_argument("--turbines", type=int,
                        default=int(os.environ.get("NUM_TURBINES", "80")))
    parser.add_argument("--sensors", type=int,
                        default=int(os.environ.get("SENSORS_PER_TURBINE", "10")))
    parser.add_argument("--interval", type=int,
                        default=int(os.environ.get("REPORT_INTERVAL", "30")))
    parser.add_argument("--speed", type=float,
                        default=float(os.environ.get("SPEED", "1")))
    parser.add_argument("--anomaly-turbines",
                        default=os.environ.get("ANOMALY_TURBINES", ""),
                        help="Comma-separated turbine IDs for anomaly injection (e.g. T001,T002)")
    parser.add_argument("--anomaly-type",
                        default=os.environ.get("ANOMALY_TYPE", ""),
                        choices=["", "ferrous_spike", "acid_rise", "moisture_surge",
                                 "viscosity_drop", "mixed"],
                        help="Type of anomaly to inject into anomaly turbines")
    parser.add_argument("--vibration-sensors", type=int,
                        default=int(os.environ.get("VIBRATION_SENSORS", "2")),
                        help="Number of vibration sensors per turbine")
    args = parser.parse_args()

    anomaly_turbine_ids = set()
    if args.anomaly_turbines:
        for tid in args.anomaly_turbines.split(","):
            tid = tid.strip()
            if tid:
                anomaly_turbine_ids.add(tid)

    client = mqtt.Client(client_id="wind-simulator", protocol=mqtt.MQTTv311)
    try:
        client.connect(args.broker, args.port, 60)
        client.loop_start()
        print(f"[simulator] Connected to MQTT broker at {args.broker}:{args.port}")
    except Exception as e:
        print(f"[simulator] Failed to connect to MQTT broker: {e}")
        return

    simulators = []
    for i in range(1, args.turbines + 1):
        tid = f"T{i:03d}"
        is_anomaly = tid in anomaly_turbine_ids

        if is_anomaly:
            degradation = random.uniform(0.3, 0.8)
            anomaly = args.anomaly_type or "mixed"
        elif i <= 15:
            degradation = random.uniform(0.05, 0.2)
            anomaly = None
        else:
            degradation = random.uniform(0.0, 0.05)
            anomaly = None

        simulators.append(TurbineSimulator(i, degradation, anomaly_type=anomaly))

    anomaly_count = sum(1 for s in simulators if s.anomaly_type)
    print(f"[simulator] {args.turbines} turbines × {args.sensors} sensors, "
          f"interval={args.interval}s, speed={args.speed}x")
    print(f"[simulator] Anomaly injection: {anomaly_count} turbines, "
          f"type={args.anomaly_type or 'none'}")
    print("[simulator] Press Ctrl+C to stop\n")

    try:
        while True:
            for sim in simulators:
                reading = sim.next_reading()
                for sensor_num in range(1, args.sensors + 1):
                    sensor_id = f"S{sensor_num:02d}"
                    sensor_reading = reading.copy()
                    for key in sensor_reading:
                        noise = random.gauss(0, abs(sensor_reading[key]) * 0.01)
                        sensor_reading[key] = round(sensor_reading[key] + noise, 2)

                    topic = f"windfarm/{sim.turbine_id}/gearbox/{sensor_id}"
                    payload = json.dumps(sensor_reading)
                    client.publish(topic, payload, qos=1)

                vib_reading = sim.next_vibration_reading()
                for vib_num in range(1, args.vibration_sensors + 1):
                    vib_id = f"V{vib_num:02d}"
                    vib_data = vib_reading.copy()
                    vib_data["sensor_id"] = vib_id
                    for key in vib_data:
                        if isinstance(vib_data[key], float):
                            noise = random.gauss(0, abs(vib_data[key]) * 0.02)
                            vib_data[key] = round(vib_data[key] + noise, 4)

                    vib_topic = f"windfarm/{sim.turbine_id}/vibration/{vib_id}"
                    vib_payload = json.dumps(vib_data)
                    client.publish(vib_topic, vib_payload, qos=1)

                if sim.anomaly_type or sim.degradation_rate > 0.3:
                    flag = "⚠" if sim.anomaly_type else " "
                    print(f"  {flag} [{sim.turbine_id}] deg={sim.degradation_rate:.2f} "
                          f"anomaly={sim.anomaly_type or '-'} | "
                          f"ferrous={reading['ferromagnetic_particles']:.1f} "
                          f"acid={reading['acid_value']:.2f} "
                          f"moisture={reading['moisture_content']:.1f}")

            print(f"[{time.strftime('%H:%M:%S')}] Published for {args.turbines} turbines")
            time.sleep(args.interval / args.speed)

    except KeyboardInterrupt:
        print("\n[simulator] Stopped")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()

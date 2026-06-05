#!/usr/bin/env python3
import json
import time
import random
import math
import paho.mqtt.client as mqtt
import argparse

MQTT_BROKER = "localhost"
MQTT_PORT = 1883
NUM_TURBINES = 80
SENSORS_PER_TURBINE = 10
REPORT_INTERVAL = 30


class TurbineSimulator:
    def __init__(self, turbine_id: int, degradation_rate: float = 0.0):
        self.turbine_id = f"T{turbine_id:03d}"
        self.degradation_rate = degradation_rate
        self.tick = 0

        self.oil_temperature = random.uniform(55.0, 65.0)
        self.moisture_content = random.uniform(50.0, 150.0)
        self.ferromagnetic_particles = random.uniform(10.0, 30.0)
        self.viscosity = random.uniform(280.0, 310.0)
        self.acid_value = random.uniform(0.5, 1.0)

        self.base_oil_temp = self.oil_temperature
        self.base_moisture = self.moisture_content
        self.base_ferrous = self.ferromagnetic_particles
        self.base_viscosity = self.viscosity
        self.base_acid = self.acid_value

    def next_reading(self) -> dict:
        self.tick += 1

        self.oil_temperature = (
            self.base_oil_temp
            + 8 * math.sin(self.tick * 0.01)
            + random.gauss(0, 2)
            + self.degradation_rate * self.tick * 0.001
        )

        self.moisture_content = (
            self.base_moisture
            + 30 * math.sin(self.tick * 0.005)
            + random.gauss(0, 10)
            + self.degradation_rate * self.tick * 0.05
        )
        self.moisture_content = max(0, self.moisture_content)

        self.ferromagnetic_particles = (
            self.base_ferrous
            + self.degradation_rate * self.tick * 0.08
            + random.gauss(0, 3)
            + 5 * math.sin(self.tick * 0.008)
        )
        self.ferromagnetic_particles = max(0, self.ferromagnetic_particles)

        self.viscosity = (
            self.base_viscosity
            + 15 * math.sin(self.tick * 0.003)
            + random.gauss(0, 5)
            + self.degradation_rate * self.tick * 0.02
        )

        self.acid_value = (
            self.base_acid
            + self.degradation_rate * self.tick * 0.005
            + random.gauss(0, 0.05)
            + 0.2 * math.sin(self.tick * 0.006)
        )
        self.acid_value = max(0, self.acid_value)

        return {
            "oil_temperature": round(self.oil_temperature, 2),
            "moisture_content": round(self.moisture_content, 2),
            "ferromagnetic_particles": round(self.ferromagnetic_particles, 2),
            "viscosity": round(self.viscosity, 2),
            "acid_value": round(self.acid_value, 2),
        }


def main():
    parser = argparse.ArgumentParser(description="Wind Turbine MQTT Simulator")
    parser.add_argument("--broker", default=MQTT_BROKER, help="MQTT broker address")
    parser.add_argument("--port", type=int, default=MQTT_PORT, help="MQTT broker port")
    parser.add_argument("--turbines", type=int, default=NUM_TURBINES, help="Number of turbines to simulate")
    parser.add_argument("--interval", type=int, default=REPORT_INTERVAL, help="Report interval in seconds")
    parser.add_argument("--speed", type=float, default=1.0, help="Simulation speed multiplier")
    args = parser.parse_args()

    client = mqtt.Client(client_id="wind-simulator", protocol=mqtt.MQTTv311)
    try:
        client.connect(args.broker, args.port, 60)
        client.loop_start()
        print(f"Connected to MQTT broker at {args.broker}:{args.port}")
    except Exception as e:
        print(f"Failed to connect to MQTT broker: {e}")
        return

    simulators = []
    for i in range(1, args.turbines + 1):
        if i <= 5:
            degradation = random.uniform(0.3, 0.8)
        elif i <= 15:
            degradation = random.uniform(0.1, 0.3)
        else:
            degradation = random.uniform(0.0, 0.1)
        simulators.append(TurbineSimulator(i, degradation))

    print(f"Simulating {args.turbines} turbines with {SENSORS_PER_TURBINE} sensors each")
    print(f"Reporting every {args.interval} seconds (speed: {args.speed}x)")
    print("Press Ctrl+C to stop\n")

    try:
        while True:
            for sim in simulators:
                reading = sim.next_reading()
                for sensor_num in range(1, SENSORS_PER_TURBINE + 1):
                    sensor_id = f"S{sensor_num:02d}"
                    sensor_reading = reading.copy()
                    for key in sensor_reading:
                        noise = random.gauss(0, abs(sensor_reading[key]) * 0.01)
                        sensor_reading[key] = round(sensor_reading[key] + noise, 2)

                    topic = f"windfarm/{sim.turbine_id}/gearbox/{sensor_id}"
                    payload = json.dumps(sensor_reading)
                    client.publish(topic, payload, qos=1)

                if sim.degradation_rate > 0.3:
                    print(f"  [{sim.turbine_id}] deg={sim.degradation_rate:.2f} | "
                          f"ferrous={reading['ferromagnetic_particles']:.1f} "
                          f"acid={reading['acid_value']:.2f} "
                          f"moisture={reading['moisture_content']:.1f}")

            print(f"[{time.strftime('%H:%M:%S')}] Published readings for {args.turbines} turbines")
            time.sleep(args.interval / args.speed)

    except KeyboardInterrupt:
        print("\nSimulator stopped")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()

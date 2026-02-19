#!/usr/bin/env python3
"""
Sensor Node Simulator - Mixed Data Types Example

Demonstrates storing complex JSON with text, boolean, and numerical values.
Simulates a realistic sensor node with status, failures, and logs.

Features:
- Configurable sensor ranges: min, max, step, and unit per sensor
- Mixed data types: strings, numbers, booleans, arrays, nested objects
- Random failures and degraded states
- Error logs and event history
- Alarm conditions
- Network connectivity issues
- Battery status simulation

Requirements:
    pip install requests

Usage:
    python sensor_node_example.py --token YOUR-TOKEN
    python sensor_node_example.py --token YOUR-TOKEN --node-id sensor-lab-01 --interval 3
    python sensor_node_example.py --token YOUR-TOKEN --failure-rate 0.3

    Configure sensors (--sensor NAME:MIN:MAX:STEP:UNIT):
    python sensor_node_example.py --token YOUR-TOKEN --sensor temp:-40:85:1:C
    python sensor_node_example.py --token YOUR-TOKEN --sensor temp:-40:85:1:C --sensor humidity:0:100:0.5:%
    python sensor_node_example.py --token YOUR-TOKEN --sensor pressure:900:1100:0.1:hPa --sensor lux:0:100000:10:lx
"""

import os
import sys
import time
import argparse
import requests
import random
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List

# Configuration
API_URL = os.environ.get("API_URL", "https://key-value.co")

def parse_sensor_spec(spec: str) -> tuple:
    """
    Parse a sensor spec string in the format NAME:MIN:MAX:STEP:UNIT.

    Examples:
        "temp:-40:85:1:C"      -> ("temp", {"min": -40, "max": 85, "step": 1, "unit": "C"})
        "humidity:0:100:0.5:%" -> ("humidity", {"min": 0, "max": 100, "step": 0.5, "unit": "%"})
    """
    parts = spec.split(":")
    if len(parts) != 5:
        raise argparse.ArgumentTypeError(
            f"Invalid sensor spec '{spec}'. Expected format: NAME:MIN:MAX:STEP:UNIT"
        )
    try:
        return (parts[0], {
            "min": float(parts[1]),
            "max": float(parts[2]),
            "step": float(parts[3]),
            "unit": parts[4],
        })
    except ValueError as e:
        raise argparse.ArgumentTypeError(
            f"Invalid numeric value in sensor spec '{spec}': {e}"
        )


# Possible failure scenarios
FAILURE_SCENARIOS = [
    {"type": "sensor_disconnected", "message": "Temperature sensor not responding", "severity": "critical"},
    {"type": "calibration_drift", "message": "Sensor calibration out of range", "severity": "warning"},
    {"type": "network_timeout", "message": "Failed to reach gateway", "severity": "error"},
    {"type": "low_battery", "message": "Battery level below 15%", "severity": "warning"},
    {"type": "memory_overflow", "message": "Data buffer overflow detected", "severity": "error"},
    {"type": "crc_error", "message": "Data integrity check failed", "severity": "error"},
    {"type": "temperature_alarm", "message": "Temperature exceeded threshold", "severity": "critical"},
]

# Status states
STATUS_STATES = ["online", "degraded", "offline", "maintenance"]


class SensorNodeSimulator:
    """Simulate a sensor node with realistic behavior including failures."""

    def __init__(self, node_id: str, sensor_configs: Dict[str, Dict], failure_rate: float = 0.1):
        self.node_id = node_id
        self.failure_rate = failure_rate
        self.sensor_configs = sensor_configs
        self.uptime_start = datetime.now(timezone.utc)
        self.total_samples = 0
        self.error_count = 0
        self.last_errors = []
        self.is_online = True
        self.battery_level = 100.0
        self.signal_strength = random.uniform(60, 100)

        # Sensor readings baseline — start at midpoint of each range
        self.readings = {}
        for name, cfg in sensor_configs.items():
            self.readings[name] = (cfg["min"] + cfg["max"]) / 2

    def simulate_step(self) -> Dict[str, Any]:
        """Simulate one time step and return node state."""
        self.total_samples += 1

        # Randomly trigger failures
        new_error = None
        if random.random() < self.failure_rate:
            failure = random.choice(FAILURE_SCENARIOS)
            new_error = {
                "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
                "type": failure["type"],
                "message": failure["message"],
                "severity": failure["severity"]
            }
            self.error_count += 1
            self.last_errors.append(new_error)
            # Keep only last 5 errors
            self.last_errors = self.last_errors[-5:]

        # Determine status based on recent errors
        if not self.is_online:
            status = "offline"
        elif any(e["severity"] == "critical" for e in self.last_errors[-3:]):
            status = "degraded"
        elif self.battery_level < 10:
            status = "degraded"
        else:
            status = "online"

        # Random connectivity issues
        if random.random() < 0.05:
            self.is_online = not self.is_online

        # Simulate battery drain
        self.battery_level = max(0, self.battery_level - random.uniform(0.1, 0.5))
        if self.battery_level <= 0:
            self.is_online = False
            status = "offline"

        # Simulate signal strength fluctuation
        self.signal_strength += random.uniform(-5, 5)
        self.signal_strength = max(0, min(100, self.signal_strength))

        # Generate sensor readings with noise based on step size, clamped to range
        for name, cfg in self.sensor_configs.items():
            noise = random.uniform(-cfg["step"], cfg["step"])
            self.readings[name] = max(cfg["min"], min(cfg["max"], self.readings[name] + noise))

        # Check alarm conditions (top/bottom 10% of range triggers alarm)
        sensor_alarms = {}
        for name, cfg in self.sensor_configs.items():
            span = cfg["max"] - cfg["min"]
            low_threshold = cfg["min"] + span * 0.1
            high_threshold = cfg["max"] - span * 0.1
            sensor_alarms[name] = self.readings[name] < low_threshold or self.readings[name] > high_threshold

        battery_alarm = self.battery_level < 15

        # Calculate uptime
        uptime_seconds = int((datetime.now(timezone.utc) - self.uptime_start).total_seconds())

        # Build the complete node state
        node_state = {
            # Identification
            "node_id": self.node_id,
            "firmware_version": "v2.4.1",
            "hardware_revision": "Rev C",

            # Status fields (text)
            "status": status,
            "location": "Lab Floor 2, Section B",

            # Boolean fields
            "is_online": self.is_online,
            "alarm_active": any(sensor_alarms.values()) or battery_alarm,
            "maintenance_mode": False,
            "data_logging_enabled": True,

            # Numerical fields
            "uptime_seconds": uptime_seconds,
            "total_samples": self.total_samples,
            "error_count": self.error_count,
            "battery_level": round(self.battery_level, 1),
            "signal_strength_dbm": round(self.signal_strength, 1),

            # Sensor readings (nested object with mixed types)
            "sensors": {
                name: {
                    "value": round(self.readings[name], 2),
                    "unit": cfg["unit"],
                    "min": cfg["min"],
                    "max": cfg["max"],
                    "step": cfg["step"],
                    "alarm": sensor_alarms[name],
                }
                for name, cfg in self.sensor_configs.items()
            },

            # Alarms object
            "alarms": {
                **{name: alarm for name, alarm in sensor_alarms.items()},
                "battery": battery_alarm,
                "connectivity": not self.is_online,
            },

            # Error log (array of objects)
            "recent_errors": self.last_errors,

            # Network info
            "network": {
                "gateway_id": "gw-001",
                "ip_address": "192.168.1.42",
                "rssi": round(self.signal_strength, 1),
                "connected": self.is_online,
                "last_ping": datetime.now(timezone.utc).isoformat() + "Z"
            },

            # Diagnostics
            "diagnostics": {
                "memory_usage_percent": round(random.uniform(30, 70), 1),
                "cpu_usage_percent": round(random.uniform(10, 50), 1),
                "disk_usage_mb": round(random.uniform(100, 500), 2),
                "last_reboot": (datetime.now(timezone.utc) - timedelta(hours=uptime_seconds/3600)).isoformat() + "Z",
                "reboot_count": random.randint(0, 5)
            },

            # Timestamps
            "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
            "last_updated": datetime.now(timezone.utc).isoformat() + "Z"
        }

        # Add current error to node state if one occurred
        if new_error:
            node_state["current_error"] = new_error

        return node_state


def store_data(base_url: str, token: str, data: Dict[str, Any]) -> Dict:
    """Store data to key-value store."""
    response = requests.post(
        f"{base_url}/api/store",
        json={"data": data},
        headers={
            "Content-Type": "application/json",
            "X-KV-Token": token
        }
    )
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser(
        description="Simulate sensor node with mixed data types",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument("--token", required=True, help="Key-value store token")
    parser.add_argument("--url", default=API_URL, help="API URL")
    parser.add_argument("--node-id", default="sensor-node-01", help="Node identifier")
    parser.add_argument("--interval", type=float, default=5.0, help="Update interval in seconds")
    parser.add_argument("--failure-rate", type=float, default=0.1,
                       help="Probability of failure per iteration (0.0-1.0)")
    parser.add_argument("--iterations", type=int, default=None,
                       help="Number of iterations (infinite if not specified)")

    parser.add_argument("--sensor", type=parse_sensor_spec, action="append",
                       metavar="NAME:MIN:MAX:STEP:UNIT",
                       help="Add a sensor (repeatable). Example: --sensor temp:-40:85:1:C")

    args = parser.parse_args()

    api_url = args.url

    # Build sensor configs from --sensor args
    if not args.sensor:
        print("Error: at least one --sensor is required.", file=sys.stderr)
        print("Example: --sensor temp:-40:85:1:C", file=sys.stderr)
        sys.exit(1)

    sensor_configs = {name: cfg for name, cfg in args.sensor}

    print(f"=== Sensor Node Simulator ===")
    print(f"Node ID: {args.node_id}")
    print(f"Interval: {args.interval}s")
    print(f"Failure rate: {args.failure_rate * 100:.1f}%")
    print(f"Iterations: {args.iterations or 'infinite'}")
    print(f"Sensors:")
    for name, cfg in sensor_configs.items():
        print(f"  {name}: {cfg['min']} to {cfg['max']} (step {cfg['step']}) [{cfg['unit']}]")
    print()

    simulator = SensorNodeSimulator(args.node_id, sensor_configs, args.failure_rate)

    iteration = 0
    try:
        while args.iterations is None or iteration < args.iterations:
            iteration += 1

            # Generate node state
            state = simulator.simulate_step()

            # Store to key-value
            result = store_data(api_url, args.token, state)

            # Display summary
            status_icon = {
                "online": "✓",
                "degraded": "⚠",
                "offline": "✗",
                "maintenance": "🔧"
            }.get(state["status"], "?")

            alarm_indicator = "🚨" if state["alarm_active"] else "  "

            sensor_parts = " ".join(
                f"{name[:4].upper()}:{s['value']:>7.1f}{s['unit']}"
                for name, s in state["sensors"].items()
            )
            print(f"[{iteration:4d}] {status_icon} {state['status']:12s} | "
                  f"{sensor_parts} | "
                  f"Batt:{state['battery_level']:5.1f}% "
                  f"Sig:{state['signal_strength_dbm']:5.1f} | "
                  f"{alarm_indicator} "
                  f"Errors:{state['error_count']} "
                  f"(v{result.get('version', 'N/A')})")

            # Show errors if they occurred
            if "current_error" in state:
                err = state["current_error"]
                print(f"      └─ [{err['severity'].upper()}] {err['type']}: {err['message']}")

            if args.iterations is None or iteration < args.iterations:
                time.sleep(args.interval)

    except KeyboardInterrupt:
        print(f"\n✓ Stopped after {iteration} iterations")
        print(f"\n=== Final Statistics ===")
        print(f"Total samples: {simulator.total_samples}")
        print(f"Total errors: {simulator.error_count}")
        print(f"Error rate: {(simulator.error_count / simulator.total_samples * 100):.1f}%")
        print(f"Battery remaining: {simulator.battery_level:.1f}%")
        print(f"Status: {state['status']}")


if __name__ == "__main__":
    try:
        main()
    except requests.exceptions.HTTPError as e:
        print(f"HTTP Error: {e}", file=sys.stderr)
        if e.response:
            print(f"Response: {e.response.text}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)

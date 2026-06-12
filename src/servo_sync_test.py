"""
Publish test motor commands so you can verify ESP8266 + servo without the camera.

Usage:
  python -m src.servo_sync_test
  python -m src.servo_sync_test --broker test.mosquitto.org
"""
from __future__ import annotations

import argparse
import json
import time

import paho.mqtt.client as mqtt

from src.mqtt_config import broker_host, broker_port, topic_movement

TOPIC = topic_movement()
DEFAULT_BROKER = broker_host()
DEFAULT_PORT = broker_port()


def main():
    parser = argparse.ArgumentParser(description="MQTT servo sync test")
    parser.add_argument("--broker", default=DEFAULT_BROKER)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()

    client = mqtt.Client(client_id="servo_sync_test")
    client.connect(args.broker, args.port, 60)
    client.loop_start()

    commands = ["MOVED_LEFT", "MOVED_LEFT", "MOVED_RIGHT", "MOVED_RIGHT", "SCAN"]
    print(f"Publishing to {TOPIC} on {args.broker}")
    print("Watch ESP Serial Monitor for CMD: lines and servo movement.")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            for status in commands:
                payload = {
                    "status": status,
                    "confidence": 0.9,
                    "target": "test",
                    "locked": False if status in ("MOVED_LEFT", "MOVED_RIGHT") else True,
                    "timestamp": time.time(),
                }
                msg = json.dumps(payload)
                client.publish(TOPIC, msg)
                print(f"Sent: {status} ({len(msg)} bytes)")
                time.sleep(2)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        client.loop_stop()


if __name__ == "__main__":
    main()

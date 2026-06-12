"""
Check whether the ESP8266 is online on MQTT and force servo move commands.

Usage:
  python -m src.mqtt_esp_check
"""
from __future__ import annotations

import json
import time

import paho.mqtt.client as mqtt

from src.mqtt_config import broker_host, broker_port, topic_heartbeat, topic_movement


def main():
    host = broker_host()
    port = broker_port()
    move_topic = topic_movement()
    hb_topic = topic_heartbeat()

    esp_seen = {"ok": False}

    def on_message(_c, _u, msg):
        try:
            data = json.loads(msg.payload.decode())
        except json.JSONDecodeError:
            return
        if data.get("node") == "esp8266":
            esp_seen["ok"] = True
            print(f"ESP heartbeat: {data}")

    sub = mqtt.Client(client_id="mqtt_esp_check_sub")
    sub.on_message = on_message
    sub.connect(host, port, 60)
    sub.subscribe(hb_topic)
    sub.loop_start()

    print(f"Broker: {host}:{port}")
    print(f"Listening for ESP on {hb_topic} (10 s)...")
    time.sleep(10)
    if esp_seen["ok"]:
        print("OK: ESP8266 is connected to the broker.")
    else:
        print("MISSING: No ESP heartbeat in 10 s.")
        print("  -> Re-flash esp8266/vision_servo/vision_servo.ino")
        print("  -> Check WiFi SSID/password in the sketch")
        print(f"  -> mqtt_server must be '{host}' (match config/mqtt.json)")

    pub = mqtt.Client(client_id="mqtt_esp_check_pub")
    pub.connect(host, port, 60)
    pub.loop_start()
    print(f"\nSending 6 test moves to {move_topic}...")
    for i in range(6):
        cmd = "MOVED_RIGHT" if i % 2 == 0 else "MOVED_LEFT"
        payload = json.dumps(
            {"status": cmd, "confidence": 0.0, "target": "test", "locked": False}
        )
        pub.publish(move_topic, payload)
        print(f"  sent {cmd}")
        time.sleep(0.5)

    print("\nIf ESP Serial Monitor shows 'MQTT:' and 'Servo ->' but horn does not move:")
    print("  -> wiring/power problem (see esp8266/servo_wiring_test/)")
    print("If Serial Monitor shows nothing after 'MQTT... OK':")
    print("  -> ESP not subscribed or wrong broker/topic")

    sub.loop_stop()
    pub.loop_stop()


if __name__ == "__main__":
    main()

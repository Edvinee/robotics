# src/mqtt_config.py
"""Shared MQTT broker settings (config/mqtt.json)."""
from __future__ import annotations

import json
import os
from pathlib import Path

_CONFIG_PATH = Path(__file__).parent.parent / "config" / "mqtt.json"


def load_mqtt_config() -> dict:
    if _CONFIG_PATH.exists():
        return json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    return {
        "host": "test.mosquitto.org",
        "port": 1883,
        "team_id": "team213",
    }


def broker_host() -> str:
    return os.environ.get("MQTT_HOST") or load_mqtt_config().get("host", "test.mosquitto.org")


def broker_port() -> int:
    env = os.environ.get("MQTT_PORT")
    if env:
        return int(env)
    return int(load_mqtt_config().get("port", 1883))


def team_id() -> str:
    return load_mqtt_config().get("team_id", "team213")


def topic_movement() -> str:
    cfg = load_mqtt_config()
    return cfg.get("topic_movement") or f"vision/{team_id()}/movement"


def topic_heartbeat() -> str:
    cfg = load_mqtt_config()
    return cfg.get("topic_heartbeat") or f"vision/{team_id()}/heartbeat"

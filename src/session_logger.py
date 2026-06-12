# src/session_logger.py
"""Structured runtime logging for assessment evidence."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional


class SessionLogger:
    def __init__(self, log_dir: Path = Path("data/logs")):
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        self.path = self.log_dir / f"session_{ts}.jsonl"
        print(f"[SessionLogger] Writing to {self.path}")

    def log(
        self,
        *,
        speaker: str,
        confidence: float,
        motor_status: str,
        lock_state: str,
        cx_norm: Optional[float] = None,
    ) -> None:
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "unix_ts": time.time(),
            "speaker": speaker,
            "confidence": round(float(confidence), 4),
            "motor_status": motor_status,
            "lock_state": lock_state,
        }
        if cx_norm is not None:
            record["cx_norm"] = round(float(cx_norm), 4)

        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

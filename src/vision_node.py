"""
vision_node.py
Vision node: single-speaker lock, tracking, and MQTT motor commands.
Topic: vision/team213/movement
"""

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import paho.mqtt.client as mqtt

sys.path.append(str(Path(__file__).parent.parent))

from src.camera import open_camera
from src.face_locking import FaceLockSystem, LockState
from src.haar_5pt import Haar5ptDetector
from src.mqtt_config import (
    broker_host,
    broker_port,
    team_id,
    topic_heartbeat,
    topic_movement,
)
from src.recognize import ArcFaceEmbedderONNX, FaceDBMatcher, load_db_npz
from src.session_logger import SessionLogger
from src.tracking_commands import CENTERED, STOPPED, compute_motor_status

DEFAULT_BROKER = broker_host()
PORT = broker_port()
TOPIC_MOVEMENT = topic_movement()
TOPIC_HEARTBEAT = topic_heartbeat()

# Slower MQTT / servo cadence (seconds between publishes)
SEARCH_PUBLISH_INTERVAL = 0.45
LOCKED_PUBLISH_INTERVAL = 0.35


def _draw_overlay(
    vis, target_name, lock_state, motor_status, confidence, cx_norm, search_phase=None
):
    motor_label = motor_status
    if search_phase:
        motor_label = f"{search_phase} ({motor_status})"
    lines = [
        f"Target: {target_name}",
        f"Lock: {lock_state.name}",
        f"Motor: {motor_label}",
        f"Confidence: {confidence * 100:.1f}%",
    ]
    if cx_norm is not None:
        lines.append(f"cx_norm: {cx_norm:.2f}")

    y = 30
    for line in lines:
        cv2.putText(
            vis, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 4, cv2.LINE_AA
        )
        cv2.putText(
            vis, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA
        )
        y += 28


class VisionNode:
    def __init__(self, broker, port, target_name):
        self.client = mqtt.Client(client_id=f"{team_id()}_vision_node")
        self.client.on_connect = self.on_connect
        self.mqtt_connected = False
        print(f"MQTT broker: {broker}:{port} topic: {TOPIC_MOVEMENT}")
        self.client.connect(broker, port, 60)
        self.client.loop_start()

        print("Initializing Face Recognition...")
        self.det = Haar5ptDetector(min_size=(70, 70))
        self.embedder = ArcFaceEmbedderONNX(input_size=(112, 112))

        db_path = Path(__file__).parent.parent / "data/db/face_db.npz"
        if not db_path.exists():
            print(f"ERROR: Face DB not found at {db_path}. Run enroll.py first!")
            sys.exit(1)

        db = load_db_npz(db_path)
        if target_name not in db:
            print(
                f"WARNING: Target '{target_name}' not in database. "
                f"Available: {list(db.keys())}"
            )

        self.matcher = FaceDBMatcher(db, dist_thresh=0.60)
        self.system = FaceLockSystem(target_name, self.matcher, self.det)
        self.logger = SessionLogger()

        self.running = True
        self.last_heartbeat = 0
        self.last_publish_time = 0
        self.mqtt_topic = TOPIC_MOVEMENT
        self.snapshot_sent = False
        self.search_publish_step = 0
        self.was_locked = False
        self.last_motor_status = None

    def on_connect(self, client, userdata, flags, rc):
        self.mqtt_connected = rc == 0
        print(f"Connected to MQTT Broker with result code {rc}")
        self.publish_heartbeat()

    def publish_movement(
        self, status, confidence=0.0, target=None, locked=False, face_image=None
    ):
        if not self.mqtt_connected:
            return
        # Keep payload small — ESP8266 PubSubClient buffer is only 256 bytes by default.
        payload = {
            "status": status,
            "confidence": round(float(confidence), 3),
            "target": target,
            "locked": bool(locked),
            "timestamp": time.time(),
        }

        self.client.publish(self.mqtt_topic, json.dumps(payload))
        print(f"Published: {status} conf={confidence:.2f} locked={locked}")

    def publish_heartbeat(self):
        payload = {
            "node": "pc_vision",
            "status": "ONLINE",
            "timestamp": time.time(),
        }
        self.client.publish(TOPIC_HEARTBEAT, json.dumps(payload))

    def run(self, camera_index=None, camera_url=None):
        indices = (camera_index,) if camera_index is not None else None
        cap = open_camera(indices=indices, url=camera_url)

        print(f"Vision Node Started. Tracking target: {self.system.target_name}")
        print(f"Publishing to {TOPIC_MOVEMENT}")

        while self.running:
            ret, frame = cap.read()
            if not ret:
                break

            frame = cv2.flip(frame, 1)
            H, W = frame.shape[:2]

            result = self.system.process_frame(frame, self.embedder)
            vis = result.vis

            is_locked = result.lock_state == LockState.LOCKED
            if is_locked:
                self.search_publish_step = 0

            motor = compute_motor_status(
                lock_state=result.lock_state,
                target_face=result.target_face,
                frame_w=W,
                lost_frames=result.lost_frames,
                max_lost_frames=self.system.MAX_LOST_FRAMES,
                searching_frames=result.searching_frames,
                search_leg_step=self.search_publish_step,
            )
            confidence = result.target_sim if is_locked or result.target_face else 0.0

            face_crop = None
            if result.target_face and not self.snapshot_sent:
                f = result.target_face
                pad = 20
                x1 = max(0, int(f.x1) - pad)
                y1 = max(0, int(f.y1) - pad)
                x2 = min(W, int(f.x2) + pad)
                y2 = min(H, int(f.y2) + pad)
                face_crop = frame[y1:y2, x1:x2]
                self.snapshot_sent = True
                print("Face snapshot captured and will be sent")

            if not is_locked and self.snapshot_sent:
                self.snapshot_sent = False

            log_status = (
                motor.search_phase if motor.is_search_sweep and motor.search_phase else motor.status
            )

            _draw_overlay(
                vis,
                self.system.target_name,
                result.lock_state,
                motor.status,
                confidence,
                motor.cx_norm,
                search_phase=motor.search_phase if motor.is_search_sweep else None,
            )

            current_time = time.time()
            publish_interval = (
                LOCKED_PUBLISH_INTERVAL if is_locked else SEARCH_PUBLISH_INTERVAL
            )

            if is_locked and not self.was_locked:
                self.publish_movement(
                    STOPPED,
                    confidence=confidence,
                    target=self.system.target_name,
                    locked=True,
                    face_image=face_crop,
                )
                self.logger.log(
                    speaker=self.system.target_name,
                    confidence=confidence,
                    motor_status=STOPPED,
                    lock_state=result.lock_state.name,
                    cx_norm=motor.cx_norm,
                )
                self.last_publish_time = current_time
                self.last_motor_status = STOPPED
                print("Lock acquired — servo hold (STOPPED)")

            elif current_time - self.last_publish_time >= publish_interval:
                if not is_locked:
                    self.search_publish_step += 1

                self.publish_movement(
                    motor.status,
                    confidence=confidence,
                    target=self.system.target_name,
                    locked=is_locked,
                    face_image=face_crop,
                )
                self.logger.log(
                    speaker=self.system.target_name,
                    confidence=confidence,
                    motor_status=log_status,
                    lock_state=result.lock_state.name,
                    cx_norm=motor.cx_norm,
                )
                self.last_publish_time = current_time
                self.last_motor_status = motor.status

            self.was_locked = is_locked

            if time.time() - self.last_heartbeat > 5:
                self.publish_heartbeat()
                self.last_heartbeat = time.time()

            cv2.imshow("Vision Node (Locked)", vis)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

        cap.release()
        cv2.destroyAllWindows()
        self.client.loop_stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--broker", type=str, default=DEFAULT_BROKER)
    parser.add_argument("--name", type=str, default="andrew")
    parser.add_argument(
        "--camera-index",
        type=int,
        default=None,
        help="USB camera index on PC (default: 1 = rig camera, from config/camera.json)",
    )
    parser.add_argument(
        "--camera-url",
        type=str,
        default=None,
        help="MJPEG/HTTP stream URL (ESP32-CAM etc.), e.g. http://192.168.4.1:81/stream",
    )
    args = parser.parse_args()

    node = VisionNode(args.broker, PORT, args.name)
    node.run(camera_index=args.camera_index, camera_url=args.camera_url)

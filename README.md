# Face Recognition with ArcFace ONNX and 5-Point Alignment

**Instructor:** Gabriel Baziramwabo  
**Organization:** Rwanda Coding Academy  

AI-powered **single-speaker face recognition and camera tracking** system for live presentations. The PC locks onto one enrolled speaker, ignores other faces, publishes motor commands over MQTT, and an ESP8266 drives a horizontal pan servo.

## Table of Contents

- [System Architecture](#system-architecture)
- [Quick Start](#quick-start)
- [Assessment Details (Week 06)](#assessment-details-week-06)
- [Recognize → Track → Command Pipeline](#recognize--track--command-pipeline)
- [MQTT Motor Commands](#mqtt-motor-commands)
- [Evidence Logging](#evidence-logging)
- [Validation Demo Script](#validation-demo-script)
- [ESP8266 Wiring (when hardware available)](#esp8266-wiring-when-hardware-available)
- [Project Structure](#project-structure)

## System Architecture

1. **Vision Node (PC)** — face detection, single-identity recognition, tracking, MQTT publish
2. **MQTT Broker (VPS)** — Mosquitto relay between PC, ESP8266, and dashboard
3. **ESP8266 (Edge)** — MQTT subscriber, servo PWM on D5 (GPIO14)
4. **Web Dashboard** — real-time status via WebSocket relay

```
USB Camera → Haar + FaceMesh 5pt → ArcFace embed → Speaker Lock
    → Motor Command (MOVED_LEFT/RIGHT/CENTERED/STOPPED/SCAN/OUT_OF_FRAME)
    → MQTT → ESP8266 Servo
```

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
cd backend && npm install
```

### 2. Enroll Speaker (10–30 samples)

```bash
python -m src.enroll --name sabo
```

Capture 10–30 aligned face samples (SPACE or auto-capture), then press `s` to save to `data/db/face_db.npz`.

### 3. Start the System

**MQTT broker** — defaults in `config/mqtt.json` (`test.mosquitto.org:1883`, no auth).

| Broker | Host | Notes |
|--------|------|-------|
| Mosquitto test (default) | `test.mosquitto.org` | Public, works from most networks |
| HiveMQ public | `broker.hivemq.com` | Alternative if Mosquitto is down |
| Class VPS | `157.173.101.159` | Previous broker; still works |
| Local dev | `localhost` | Run `mosquitto -c mosquitto.conf` |

To change broker: edit `config/mqtt.json`, then update `mqtt_server` in `esp8266/vision_servo/vision_servo.ino` and re-flash the ESP.

**PC — Backend (HTTP dashboard + WebSocket relay):**

```bash
cd backend
npm start
```

Dashboard: **http://localhost:8080** (WebSocket on port **9002**)

**PC — Vision node:**

```bash
python -m src.vision_node --name sabo
```

Override broker: `--broker test.mosquitto.org` or set `MQTT_HOST` / `MQTT_PORT` env vars.

**Servo sync test (no camera):**

```bash
python -m src.servo_sync_test
```

**PC-only MQTT monitor:**

```bash
mosquitto_sub -h test.mosquitto.org -t "vision/team213/movement" -v
```

### 4. Flash ESP8266 (when hardware available)

Upload `esp8266/vision_servo/vision_servo.ino` via Arduino IDE. Update WiFi credentials in the sketch before flashing.

## Assessment Details (Week 06)

### Activities Covered

| Activity | Implementation |
|----------|----------------|
| Speaker enrollment | `src/enroll.py` — 10–30 samples, mean ArcFace template |
| Single-identity lock | `src/face_locking.py` — track enrolled speaker only |
| Tracking + commands | `src/tracking_commands.py` + `src/vision_node.py` |
| MQTT motor control | `src/vision_node.py` → ESP8266 `vision_servo.ino` |
| Evidence logging | `data/logs/session_*.jsonl`, `data/logs/mqtt_relay.jsonl`, `<name>_history_*.txt` |

### MQTT Topics

- `vision/team213/movement` — JSON: `status`, `confidence`, `target`, `locked`, `timestamp`, optional `face_image`
- `vision/team213/heartbeat` — PC and ESP8266 health

## Recognize → Track → Command Pipeline

```mermaid
flowchart TD
    A[CaptureFrame] --> B[DetectAllFaces]
    B --> C[AlignAndEmbed]
    C --> D{MatchEnrolledSpeaker?}
    D -->|No| E[IgnoreOtherFaces]
    D -->|Yes| F{LockState}
    F -->|SEARCHING| G[LOCK_ACQUIRED]
    G --> H[LOCKED]
    F -->|LOCKED| I{FaceVisible?}
    I -->|Yes| J[ComputeCxNorm]
    J --> K{ErrorBand}
    K -->|Left| L[MOVED_LEFT]
    K -->|Right| M[MOVED_RIGHT]
    K -->|Center| N[CENTERED_or_STOPPED]
    I -->|BriefLoss| O[STOPPED_hold]
    I -->|Lost10Frames| P[SEARCHING_SCAN]
    P --> Q[SCAN_untilReacquire]
    Q -->|Found| H
    Q -->|Timeout| R[OUT_OF_FRAME]
    L --> S[PublishMQTT]
    M --> S
    N --> S
    O --> S
    P --> S
    R --> S
```

## MQTT Motor Commands

| Status | When emitted | Servo action |
|--------|--------------|--------------|
| `MOVED_LEFT` | Speaker left of center (cx_norm < 0.4) | Pan left −3° |
| `MOVED_RIGHT` | Speaker right of center (cx_norm > 0.6) | Pan right +3° |
| `CENTERED` | Speaker in deadband, recently moved | Hold position |
| `STOPPED` | In deadband and settled, or brief occlusion | Hold position |
| `SCAN` | Searching for enrolled speaker | Auto-sweep |
| `OUT_OF_FRAME` | Extended search with no speaker | Sweep / hold |

Deadband: horizontal center band **0.4–0.6** (normalized frame width).

## Evidence Logging

| Log | Location | Contents |
|-----|----------|----------|
| Session log | `data/logs/session_<timestamp>.jsonl` | speaker, confidence, motor_status, lock_state, cx_norm, timestamps |
| MQTT relay | `data/logs/mqtt_relay.jsonl` | All movement messages received by backend |
| Action history | `<name>_history_<timestamp>.txt` | LOCK_ACQUIRED, BLINK, SMILE, LOCK_LOST events |

## Validation Demo Script

Run with vision node + optional `mosquitto_sub` or dashboard open.

1. **Single speaker** — only enrolled face in frame → `LOCKED`, `CENTERED` or `STOPPED`
2. **Multiple faces** — second person enters → system keeps tracking enrolled speaker only
3. **Occlusion** — hand over face briefly → `STOPPED` for up to 10 frames, then re-lock
4. **Cross-frame movement** — walk left/right → `MOVED_LEFT` / `MOVED_RIGHT`
5. **Leave frame** — speaker exits → `SCAN`, then `OUT_OF_FRAME` after extended search

## ESP8266 Wiring (when hardware available)

| Connection | Pin |
|------------|-----|
| Servo signal (orange) | **D5 / GPIO14** |
| Servo VCC (red) | External **5 V** supply |
| Servo GND (brown) | Common GND with ESP8266 and supply |
| ESP8266 power | USB or regulated 5 V via VIN |

**Safety notes:**

- Use a dedicated 5 V supply for the servo (≥ 1 A for SG90); do not power the servo from the ESP 3.3 V pin under load.
- Tie all grounds together (ESP8266, servo, supply).
- Leave mechanical rotation limits; avoid binding the USB camera cable during pan.

## Project Structure

```
FaceLockingServo/
├── src/
│   ├── enroll.py            # Speaker enrollment (10–30 samples)
│   ├── face_locking.py      # Single-identity lock state machine
│   ├── tracking_commands.py # Motor status generation (spec commands)
│   ├── vision_node.py       # MQTT publisher + tracking loop
│   ├── session_logger.py    # JSONL evidence logging
│   ├── camera.py            # Camera index auto-detection
│   ├── haar_5pt.py          # Detection + 5pt landmarks
│   └── recognize.py         # Multi-face recognition demo
├── backend/server.js        # MQTT → WebSocket relay + log
├── dashboard/index.html     # Live dashboard (?ws=host&port=9002)
├── esp8266/vision_servo/    # Arduino firmware
├── data/db/                 # face_db.npz
├── data/logs/               # Session + MQTT evidence logs
└── models/                  # ArcFace ONNX + face_landmarker.task
```

## Face Locking

1. **Search** — ArcFace scans for the enrolled speaker (`SCAN`)
2. **Lock** — on match, track bounding box (`LOCKED`)
3. **Re-acquire** — 10-frame grace during brief occlusion (`STOPPED`), then `SCAN` if lost
4. **Actions** — blinks, smiles logged to `<name>_history_*.txt`

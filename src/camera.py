# src/camera.py
"""
Camera access for the vision pipeline.

Architecture note:
- Face recognition runs on the PC (not ESP8266).
- Plug the rig/external USB camera into the PC.
- On Windows, DirectShow (CAP_DSHOW) is required for reliable HD capture.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import cv2

MIN_FRAME_WIDTH = 320
PREFERRED_WIDTH = 1280
PREFERRED_HEIGHT = 720
DEFAULT_SCAN_INDICES = (0, 1, 2, 3)
CONFIG_PATH = Path(__file__).parent.parent / "config" / "camera.json"


def _backend() -> int:
    if sys.platform == "win32":
        return cv2.CAP_DSHOW
    return cv2.CAP_ANY


def _load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _try_open_index(idx: int, backend: int) -> Tuple[Optional[cv2.VideoCapture], Optional[Tuple[int, int]]]:
    cap = cv2.VideoCapture(int(idx), backend)
    if not cap.isOpened():
        cap.release()
        return None, None

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, PREFERRED_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, PREFERRED_HEIGHT)

    ok, frame = cap.read()
    if not ok or frame is None:
        cap.release()
        return None, None

    h, w = frame.shape[:2]
    if w < MIN_FRAME_WIDTH:
        cap.release()
        return None, None

    return cap, (w, h)


def probe_cameras(indices: Iterable[int] = DEFAULT_SCAN_INDICES) -> List[dict]:
    """List working cameras and resolutions (for troubleshooting)."""
    backend = _backend()
    results = []
    for idx in indices:
        cap, size = _try_open_index(idx, backend)
        if cap is not None and size is not None:
            results.append({"index": idx, "width": size[0], "height": size[1]})
            cap.release()
        else:
            results.append({"index": idx, "width": None, "height": None})
    return results


def open_camera(
    indices: Optional[Iterable[int]] = None,
    url: Optional[str] = None,
    auto_best: bool = False,
) -> cv2.VideoCapture:
    """
    Open a video source. On Windows uses DirectShow for HD external cameras.

    Set config/camera.json:
      { "index": 0 }           - force one index
      { "auto": true }         - pick highest resolution
    """
    cfg = _load_config()
    backend = _backend()

    stream_url = url or cfg.get("url") or os.environ.get("FACE_CAMERA_URL")
    if stream_url:
        cap = cv2.VideoCapture(stream_url)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                print(f"[camera] Using stream URL: {stream_url}")
                return cap
        cap.release()
        raise RuntimeError(f"Failed to open camera stream: {stream_url}")

    use_auto = auto_best or cfg.get("auto", False)

    if indices is None:
        idx_cfg = cfg.get("index")
        if idx_cfg is not None and not use_auto:
            indices = (int(idx_cfg),)
        elif "indices" in cfg and not use_auto:
            indices = tuple(int(i) for i in cfg["indices"])
        else:
            env_idx = os.environ.get("FACE_CAMERA_INDEX")
            if env_idx is not None and not use_auto:
                indices = (int(env_idx),)
            else:
                indices = tuple(cfg.get("scan_indices", DEFAULT_SCAN_INDICES))

    if use_auto:
        best_cap = None
        best_size = (0, 0)
        best_idx = None
        for idx in indices:
            cap, size = _try_open_index(idx, backend)
            if cap is None or size is None:
                continue
            if size[0] * size[1] > best_size[0] * best_size[1]:
                if best_cap is not None:
                    best_cap.release()
                best_cap = cap
                best_size = size
                best_idx = idx
            else:
                cap.release()
        if best_cap is not None:
            print(f"[camera] Auto-selected index {best_idx} ({best_size[0]}x{best_size[1]})")
            return best_cap
        raise RuntimeError(
            f"No HD camera found among indices {list(indices)}. "
            "Plug external USB camera into PC and run: python -m src.camera --list"
        )

    for idx in indices:
        cap, size = _try_open_index(idx, backend)
        if cap is not None:
            print(f"[camera] Using USB camera index {idx} ({size[0]}x{size[1]})")
            return cap

    raise RuntimeError(
        f"Failed to open camera. Tried indices: {list(indices)}. "
        "Run: python -m src.camera --list"
    )


def main():
    parser = argparse.ArgumentParser(description="Test or list PC cameras")
    parser.add_argument("--list", action="store_true", help="List camera indices and resolutions")
    parser.add_argument("--index", type=int, default=None, help="Force camera index for test")
    args = parser.parse_args()

    if args.list:
        print("Scanning cameras (Windows DirectShow)...")
        for r in probe_cameras():
            if r["width"]:
                print(f"  index {r['index']}: {r['width']}x{r['height']}  <-- usable")
            else:
                print(f"  index {r['index']}: not available or too small")
        print("\nTip: use the index with the highest resolution (external HD camera).")
        print("Set config/camera.json: { \"index\": 0 } or { \"auto\": true }")
        return

    indices = (args.index,) if args.index is not None else None
    cap = open_camera(indices=indices)
    print("Camera test. Press 'q' to quit.")

    while True:
        ok, frame = cap.read()
        if not ok:
            print("Failed to read frame.")
            break
        cv2.imshow("Camera Test", frame)
        if (cv2.waitKey(1) & 0xFF) == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

# src/_mediapipe_compat.py
"""
Compatibility shim: wraps mediapipe Tasks API (>=0.10.15) to look like the
removed mp.solutions.face_mesh.FaceMesh API used throughout this project.

Usage (drop-in replacement):
    from ._mediapipe_compat import FaceMeshCompat
    fm = FaceMeshCompat(max_num_faces=1, min_detection_confidence=0.5)
    result = fm.process(rgb_numpy)
    if result.multi_face_landmarks:
        lm = result.multi_face_landmarks[0].landmark
        x, y = lm[33].x, lm[33].y  # normalized [0,1]
"""

from __future__ import annotations

import urllib.request
import zipfile
from pathlib import Path

_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
_MODEL_DIR = Path(__file__).parent.parent / "models"
_MODEL_PATH = _MODEL_DIR / "face_landmarker.task"
_EXPECTED_MIN_BYTES = 3_000_000


def _is_valid_task_model(path: Path) -> bool:
    if not path.is_file():
        return False
    size = path.stat().st_size
    if size < _EXPECTED_MIN_BYTES:
        return False
    try:
        with zipfile.ZipFile(path) as zf:
            return "face_detector.tflite" in zf.namelist()
    except zipfile.BadZipFile:
        return False


def _ensure_model() -> str:
    _MODEL_DIR.mkdir(exist_ok=True)
    exists = _MODEL_PATH.exists()
    size = _MODEL_PATH.stat().st_size if exists else 0
    valid = _is_valid_task_model(_MODEL_PATH) if exists else False

    if not valid:
        if exists:
            print(
                f"[mediapipe_compat] Corrupt or incomplete model ({size} bytes) at "
                f"{_MODEL_PATH}, re-downloading..."
            )
            _MODEL_PATH.unlink(missing_ok=True)
        else:
            print(f"[mediapipe_compat] Downloading face landmarker model to {_MODEL_PATH} ...")
        urllib.request.urlretrieve(_MODEL_URL, _MODEL_PATH)
        print("[mediapipe_compat] Download complete.")
        valid = _is_valid_task_model(_MODEL_PATH)
        if not valid:
            raise RuntimeError(
                f"Failed to download a valid face landmarker model to {_MODEL_PATH}"
            )
    return str(_MODEL_PATH)


class _CompatLandmarkList:
    __slots__ = ("landmark",)

    def __init__(self, lm_list):
        self.landmark = lm_list  # list of NormalizedLandmark with .x/.y/.z


class _CompatResult:
    __slots__ = ("multi_face_landmarks",)

    def __init__(self, task_result):
        if task_result and task_result.face_landmarks:
            self.multi_face_landmarks = [
                _CompatLandmarkList(lm) for lm in task_result.face_landmarks
            ]
        else:
            self.multi_face_landmarks = None


class FaceMeshCompat:
    """
    Drop-in replacement for mp.solutions.face_mesh.FaceMesh using the Tasks API.
    Accepts the same constructor kwargs; unused ones (refine_landmarks) are silently ignored.
    """

    def __init__(
        self,
        *,
        static_image_mode: bool = False,
        max_num_faces: int = 1,
        refine_landmarks: bool = True,
        min_detection_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
    ):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            FaceLandmarker,
            FaceLandmarkerOptions,
            RunningMode,
        )

        self._mp = mp
        model_path = _ensure_model()
        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model_path),
            running_mode=RunningMode.IMAGE,
            num_faces=max_num_faces,
            min_face_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
        )
        self._landmarker = FaceLandmarker.create_from_options(options)

    def process(self, rgb_numpy) -> _CompatResult:
        mp_image = self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB, data=rgb_numpy
        )
        result = self._landmarker.detect(mp_image)
        return _CompatResult(result)

    def close(self):
        self._landmarker.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

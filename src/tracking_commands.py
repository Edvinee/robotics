# src/tracking_commands.py
"""Motor command generation for single-speaker face tracking (assessment spec)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .face_locking import LockState

MOVED_LEFT = "MOVED_LEFT"
MOVED_RIGHT = "MOVED_RIGHT"
CENTERED = "CENTERED"
STOPPED = "STOPPED"
SCAN = "SCAN"
OUT_OF_FRAME = "OUT_OF_FRAME"

DEADBAND_LEFT = 0.4
DEADBAND_RIGHT = 0.6
STOPPED_FRAMES = 15
OUT_OF_FRAME_FRAMES = 90
# Every search publish sends a pan step (no SCAN-only pauses to ESP)
SEARCH_PUBLISH_STEPS_PER_LEG = 8
SEARCH_MOVE_EVERY_N = 1


@dataclass
class MotorCommand:
    status: str
    cx_norm: Optional[float] = None
    is_search_sweep: bool = False
    search_phase: Optional[str] = None  # SCAN | OUT_OF_FRAME for logging/display
    should_move: bool = True


def _search_sweep_command(search_publish_step: int, search_phase: str) -> MotorCommand:
    """Pan the rig camera left/right while searching for the enrolled speaker."""
    leg = search_publish_step // SEARCH_PUBLISH_STEPS_PER_LEG
    direction = MOVED_RIGHT if leg % 2 == 0 else MOVED_LEFT
    return MotorCommand(
        status=direction,
        is_search_sweep=True,
        search_phase=search_phase,
        should_move=True,
    )


def compute_motor_status(
    lock_state: LockState,
    target_face,
    frame_w: int,
    lost_frames: int,
    max_lost_frames: int,
    searching_frames: int,
    centered_streak: int = 0,
    search_leg_step: int = 0,
) -> MotorCommand:
    """
    Map lock/tracking state to assessment motor commands.

    LOCKED + visible  -> STOPPED (hold position where face was found)
    LOCKED + brief loss -> STOPPED (hold during occlusion grace)
    SEARCHING         -> slow pan MOVED_LEFT/RIGHT until lock
    """
    if lock_state == LockState.LOCKED:
        cx_norm = None
        if target_face is not None and lost_frames == 0:
            cx = (target_face.x1 + target_face.x2) / 2.0
            cx_norm = cx / max(frame_w, 1)
        return MotorCommand(status=STOPPED, cx_norm=cx_norm, should_move=False)

    if lock_state == LockState.SEARCHING:
        phase = OUT_OF_FRAME if searching_frames >= OUT_OF_FRAME_FRAMES else SCAN
        return _search_sweep_command(search_leg_step, phase)

    return _search_sweep_command(search_leg_step, SCAN)

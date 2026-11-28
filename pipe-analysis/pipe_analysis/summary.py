"""Pipe summary: worst defect status wins; escalate unless an urgent defect exists.

Round 1: no coverage yet (unverified stretches arrive with coverage.py in Round 2).
"""

from __future__ import annotations

from pipe_analysis.models import (ALL_STATUSES, Defect, Frame, FrameQuality, Mode, PipeSummary,
                                  Status, rank)


def _core(reason: str) -> str:
    """Reason without the 'LEVEL: ' prefix."""
    return reason.split(": ", 1)[1] if ": " in reason else reason


def build_summary(defects: list[Defect], frames: list[Frame], mode: Mode, pipe_id: str,
                  diameter_mm: float | None = None) -> PipeSummary:
    counts = {s.value: 0 for s in ALL_STATUSES}
    for d in defects:
        counts[d.status.value] += 1
    usable = sum(1 for f in frames if f.quality == FrameQuality.USABLE)
    ladder = [d for d in defects if d.status != Status.ESCALATE]
    escalated = [d for d in defects if d.status == Status.ESCALATE]
    worst = max(ladder, key=lambda d: rank(d.status), default=None)

    def describe(d: Defect) -> str:
        at = f" at {d.distance_m:.1f} m" if d.distance_m is not None else f" ({d.best_frame})"
        return f"{d.defect_id} {_core(d.reason)}{at}"

    if worst is not None and worst.status == Status.URGENT:
        status = Status.URGENT
        reason = f"URGENT: {describe(worst)}"
        if escalated:
            reason += f"; also {len(escalated)} defect(s) need human review"
    elif escalated:
        status = Status.ESCALATE
        reason = f"ESCALATE: {len(escalated)} defect(s) need human review, e.g. {describe(escalated[0])}"
    elif worst is not None:
        status = worst.status
        reason = f"{status.value.upper()}: {describe(worst)}"
        if status == Status.OK:
            reason = f"OK: only acceptable hairline cracks found ({len(defects)}), no action"
    else:
        status = Status.OK
        reason = f"OK: no cracks found in {usable} usable frame(s)"
    dists = [f.distance_m for f in frames if f.distance_m is not None]
    return PipeSummary(
        pipe_id=pipe_id, mode=mode, status=status, reason=reason, defect_counts=counts,
        frames_total=len(frames), frames_usable=usable, diameter_mm=diameter_mm,
        pipe_extent_m=[min(dists), max(dists)] if mode == Mode.RUN and dists else None,
    )

"""The frame gate (data-model.md FrameScore; feature 009 research R3/R11): a sampled frame "has a
crack" when the detector's score and crack area both reach their thresholds. Only such frames
give crack outlines to the rating engine (app/pipeline/analysis.py); grouping frames into cracks
and rating them is the engine's job (constitution Principle VIII)."""
from __future__ import annotations

from .. import config


def frame_has_crack(score: float, area: float, *, score_threshold: float | None = None,
                    area_threshold: float | None = None) -> bool:
    st = config.SCORE_THRESHOLD if score_threshold is None else score_threshold
    at = config.AREA_THRESHOLD if area_threshold is None else area_threshold
    return score >= st and area >= at


def crack_frames(rows: list[tuple[float, float, float]]) -> list[float]:
    """Times of the rows (timeSec, score, area) that pass the gate."""
    return [t for t, s, a in rows if frame_has_crack(s, a)]

"""Verified vs unverified stretches of the pipe (research R13). Interval arithmetic only."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from pipe_analysis.models import Frame, FrameQuality, UnverifiedStretch, ViewType


@dataclass
class Coverage:
    extent: list[float]
    verified_m: float
    unverified_m: float
    share: float
    stretches: list[UnverifiedStretch] = field(default_factory=list)
    gaps: list[tuple[float, float]] = field(default_factory=list)  # all gaps, incl. short ones

    def is_verified(self, d: float) -> bool:
        return self.extent[0] <= d <= self.extent[1] and not any(a <= d <= b for a, b in self.gaps)


def frame_cause(f: Frame) -> str:
    if f.quality == FrameQuality.TOO_DARK:
        return "too_dark"
    if f.quality == FrameQuality.BLURRED:
        return "blurred"
    if f.quality == FrameQuality.UNKNOWN:
        return "quality_unknown"
    if f.view == ViewType.UNKNOWN:
        return "pipe_center_not_found"
    return "no_frames"


def verifies(f: Frame) -> bool:
    return f.quality == FrameQuality.USABLE and f.view != ViewType.UNKNOWN and f.distance_m is not None


def compute_coverage(frames: list[Frame], cfg: dict, pipe_length_m: float | None = None) -> Coverage | None:
    c = cfg["coverage"]
    dists = [f.distance_m for f in frames if f.distance_m is not None]
    if not dists:
        return None
    lo, hi = 0.0, float(pipe_length_m or max(dists))
    covered = sorted((f.distance_m, f.distance_m + c["frame_coverage_m"]) for f in frames if verifies(f))
    gaps, cur = [], lo
    for a, b in covered:
        if a > cur:
            gaps.append((cur, min(a, hi)))
        cur = max(cur, b)
        if cur >= hi:
            break
    if cur < hi:
        gaps.append((cur, hi))
    gaps = [(round(a, 3), round(b, 3)) for a, b in gaps if b > a]
    unverified = sum(b - a for a, b in gaps)
    stretches = []
    for a, b in gaps:
        if b - a < c["min_gap_m"]:
            continue
        inside = [f for f in frames if f.distance_m is not None and not verifies(f)
                  and a - c["frame_coverage_m"] < f.distance_m <= b]
        causes = Counter(frame_cause(f) for f in inside)
        cause = causes.most_common(1)[0][0] if causes else "no_frames"
        stretches.append(UnverifiedStretch(a, b, round(b - a, 3), cause, len(inside)))
    length = hi - lo
    return Coverage([lo, hi], round(length - unverified, 3), round(unverified, 3),
                    round(unverified / length, 4) if length > 0 else 0.0, stretches, gaps)

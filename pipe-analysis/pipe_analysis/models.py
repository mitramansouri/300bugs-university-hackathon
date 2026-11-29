"""Plain dataclasses and enums (field names = defects.json keys, see data-model.md)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Status(StrEnum):
    OK = "ok"
    MONITOR = "monitor"
    PLAN_REPAIR = "plan_repair"
    URGENT = "urgent"
    ESCALATE = "escalate"


class ViewType(StrEnum):
    TUNNEL = "tunnel"
    CLOSE_UP = "close_up"
    UNKNOWN = "unknown"


class FrameQuality(StrEnum):
    USABLE = "usable"
    TOO_DARK = "too_dark"
    BLURRED = "blurred"
    UNKNOWN = "unknown"


class Mode(StrEnum):
    STILL_IMAGES = "still_images"
    RUN = "run"


# Status ladder: ok < monitor < plan_repair < urgent. `escalate` is outside the ladder.
LADDER = [Status.OK, Status.MONITOR, Status.PLAN_REPAIR, Status.URGENT]
ALL_STATUSES = LADDER + [Status.ESCALATE]


def rank(status: Status) -> int:
    """Position on the ladder; escalate gets -1 (it is not comparable)."""
    return LADDER.index(status) if status in LADDER else -1


def max_status(levels: list[Status]) -> Status:
    """Highest ladder level among `levels` (ok if empty). Escalate is ignored here."""
    ladder_levels = [s for s in levels if s in LADDER]
    return max(ladder_levels, key=rank) if ladder_levels else Status.OK


def bump(status: Status) -> Status:
    """Raise one ladder level, capped at urgent. Escalate stays escalate."""
    if status not in LADDER:
        return status
    return LADDER[min(rank(status) + 1, len(LADDER) - 1)]


@dataclass
class Frame:
    frame_id: str
    image_path: str | None
    width: int
    height: int
    image_id: int = 0
    timestamp_s: float | None = None
    distance_m: float | None = None
    distance_source: str | None = None
    view_input: str | None = None  # optional override from run.json
    quality: FrameQuality = FrameQuality.UNKNOWN
    quality_reason: str = "not assessed"
    view: ViewType = ViewType.UNKNOWN
    view_source: str = "detected"
    center_xy: tuple[float, float] | None = None
    center_note: str | None = None
    r_far: float | None = None  # radius of the dark far-end blob (px)
    center_source: str | None = None  # detected | input | ai_suggested (002)
    ai_view: str | None = None  # AI-suggested view type (002 US3)
    ai_centre_note: str | None = None

    @property
    def image_size(self) -> tuple[int, int]:
        return (self.width, self.height)


@dataclass
class Geometry:
    length_px: float = 0.0
    length_rel: float = 0.0
    width_px_median: float = 0.0
    width_px_max: float = 0.0
    width_rel: float = 0.0
    width_approximate: bool = True
    arms: int = 0
    branch_points: int = 0
    cluster_size: int = 1
    image_orientation: str = "diagonal"
    clock: float | None = None
    clock_from: float | None = None
    clock_to: float | None = None
    clock_note: str | None = None
    span_deg: float | None = None
    orientation: str | None = None
    orientation_note: str | None = None
    length_mm: float | None = None
    length_mm_note: str | None = None
    radial_extent_px: float | None = None
    arc_extent_px: float | None = None


@dataclass
class Observation:
    obs_id: str
    frame_id: str
    annotation_id: int
    class_name: str
    model_score: float | None
    area_px: int
    bbox_px: list[int]
    geometry: Geometry
    segmentation: object = field(default=None, repr=False)  # raw COCO segmentation (for re-drawing)


@dataclass
class Change:
    label: str
    text: str
    previous_defect_id: str | None = None
    measure: str | None = None
    previous_value: float | None = None
    current_value: float | None = None
    growth_pct: float | None = None


@dataclass
class FiredRule:
    rule_id: str
    level: Status
    value: float | str | None
    threshold: float | str | None
    text: str


@dataclass
class Defect:
    defect_id: str
    class_name: str
    best_frame: str
    view: ViewType
    geometry: Geometry
    observation_ids: list[str]
    distance_m: float | None = None
    distance_note: str = "no distance (still image)"
    seen_from_m: float | None = None
    seen_to_m: float | None = None
    model_score: float | None = None
    model_score_note: str = "raw model score, not a probability"
    status: Status = Status.ESCALATE
    reason: str = ""
    fired_rules: list[FiredRule] = field(default_factory=list)
    change: Change | None = None
    usable: bool = True  # seen on at least one usable frame
    best_quality: str = "usable"
    center_note: str | None = None
    annotated_image: str | None = None
    ai_opinion: dict | None = None  # 002: AIOpinion (data-model.md), advisory only
    provisional: bool = False  # 002: true only for AI-centre re-ratings
    position_source: str = "detected"  # detected | input | ai_suggested
    original_reason: str | None = None  # escalate reason before AI-centre re-rating
    best_obs: Observation | None = field(default=None, repr=False)  # internal, not serialised

    @property
    def observation_count(self) -> int:
        return len(self.observation_ids)


@dataclass
class UnverifiedStretch:
    from_m: float
    to_m: float
    length_m: float
    cause: str
    frame_count: int = 0


@dataclass
class PipeSummary:
    pipe_id: str
    mode: Mode
    status: Status
    reason: str
    defect_counts: dict[str, int]
    frames_total: int
    frames_usable: int
    diameter_mm: float | None = None
    pipe_extent_m: list[float] | None = None
    verified_length_m: float | None = None
    unverified_length_m: float | None = None
    unverified_share: float | None = None
    unverified_stretches: list[UnverifiedStretch] = field(default_factory=list)
    change_counts: dict[str, int] | None = None
    ai_summary: dict | None = None  # 002: counts, disagreements, model

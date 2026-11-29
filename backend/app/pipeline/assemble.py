"""Builds inspection.json v2 (specs/009-pipe-analysis-engine/contracts/inspection.schema.json;
data-model.md Inspection.schemaVersion, Crack.*, Section.*). Crack statuses and the pipe verdict
come from the rating engine (app/pipeline/analysis.py); this module only places the engine's
defects on the timeline and the route and groups them into fixed-length sections."""
from __future__ import annotations

import math
import shutil
from pathlib import Path

import cv2

from .. import config
from .analysis import EngineResult
from .geometry import point_at_distance, route_length
from .video_io import read_frame_at

SCHEMA_VERSION = 2

# data-model.md RatingStatus (plain words, FR-005a). Ladder order; escalate is outside it.
STATUS_WORDS = {
    "ok": "OK, no action",
    "monitor": "Keep an eye on it",
    "plan_repair": "Plan a repair",
    "urgent": "Urgent repair",
    "escalate": "Needs expert review",
}
LADDER = ["ok", "monitor", "plan_repair", "urgent"]


def mismatch_warning(route_len: float, speed: float, duration: float) -> str | None:
    driven = speed * duration
    if route_len <= 0:
        return None
    if abs(driven - route_len) / route_len > config.MISMATCH_RATIO:
        return (
            f"The route is {route_len:.1f} m long, but the video covers about {driven:.1f} m. "
            "Crack distances may be off."
        )
    return None


def section_verdict(cracks: list[dict]) -> tuple[str, str]:
    """data-model.md Section.status and Section.reason: worst ladder status of the section's cracks;
    escalate when all of them need expert review; ok without cracks."""
    if not cracks:
        return "ok", "No cracks found."
    placed = [c for c in cracks if c["status"] != "escalate"]
    review = len(cracks) - len(placed)
    if not placed:
        return "escalate", f"{review} {'crack needs' if review == 1 else 'cracks need'} expert review."
    worst = max(placed, key=lambda c: LADDER.index(c["status"]))
    words = STATUS_WORDS[worst["status"]]
    if len(cracks) == 1:
        text = f"1 crack: {words} ({worst['id']})."
    else:
        text = f"{len(cracks)} cracks; worst: {words} ({worst['id']})."
    if review:
        text += f" {review} {'needs' if review == 1 else 'need'} expert review."
    return worst["status"], text


def build_sections(route_length_m: float, cracks: list[dict], section_len_m: float | None = None) -> list[dict]:
    """Assigns crack["sectionId"] in place and returns the sections (overview only, FR-007)."""
    L = config.SECTION_LENGTH_M if section_len_m is None else section_len_m
    n = max(1, math.ceil(route_length_m / L - 1e-9))
    buckets: list[list[dict]] = [[] for _ in range(n)]
    for c in cracks:
        idx = min(int(c["distanceM"] // L), n - 1)
        buckets[idx].append(c)
        c["sectionId"] = f"S{idx + 1}"
    sections = []
    for k, cs in enumerate(buckets):
        status, reason = section_verdict(cs)
        sections.append({
            "id": f"S{k + 1}",
            "fromM": round(k * L, 3),
            "toM": round(min((k + 1) * L, route_length_m), 3),
            "status": status,
            "reason": reason,
            "crackIds": [c["id"] for c in cs],
        })
    return sections


def _write_stills(folder: Path, cid: str, time_sec: float, fps: float, annotated: Path | None) -> None:
    frames_dir = folder / "frames"
    frames_dir.mkdir(exist_ok=True)
    frame = read_frame_at(folder / "original.mp4", time_sec, fps)
    if frame is not None:
        cv2.imwrite(str(frames_dir / f"{cid}.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    img = cv2.imread(str(annotated)) if annotated is not None and annotated.is_file() else None
    if img is None and frame is not None:
        img = frame
    if img is not None:
        cv2.imwrite(str(frames_dir / f"{cid}-outlined.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 90])


def build_inspection(
    *,
    insp_id: str,
    folder: Path,
    created_at: str,
    fps: float,
    duration_sec: float,
    speed_mps: float,
    route: list[tuple[float, float]],
    engine: EngineResult,
    source: str,
    model_name: str,
    extra_warnings: list[str] | None = None,
) -> dict:
    L = route_length(route)
    warnings = list(extra_warnings or [])
    w = mismatch_warning(L, speed_mps, duration_sec)
    if w:
        warnings.append(w)
    warnings += [f"Crack rating: {m}" for m in engine.warnings]

    cracks: list[dict] = []
    for n, d in enumerate(sorted(engine.defects, key=lambda d: (d["timeSec"], d["defectId"])), start=1):
        cid = f"C{n}"
        dist = min(speed_mps * d["timeSec"], L)
        x, y = point_at_distance(route, dist)
        annotated = engine.analysis_dir / d["annotatedImage"] if engine.analysis_dir and d.get("annotatedImage") else None
        _write_stills(folder, cid, d["timeSec"], fps, annotated)
        length = max(0.0, speed_mps * (d["endSec"] - d["startSec"]) - config.VIEW_DEPTH_M) * 100
        cracks.append({
            "id": cid,
            "defectId": d["defectId"],
            "sectionId": "",
            "timeSec": d["timeSec"],
            "startSec": d["startSec"],
            "endSec": d["endSec"],
            "distanceM": round(dist, 3),
            "point": [round(x, 3), round(y, 3)],
            "lengthCm": round(length),
            "confidence": d["confidence"],
            "needsReview": d["confidence"] < config.REVIEW_THRESHOLD or d["status"] == "escalate",
            "status": d["status"],
            "reason": d["reason"],
            "firedRules": d["firedRules"],
            "clock": d["clock"],
            "clockFrom": d["clockFrom"],
            "clockTo": d["clockTo"],
            "spanDeg": d["spanDeg"],
            "orientation": d["orientation"],
            "positionNote": d["positionNote"],
            "frameUrl": f"/files/{insp_id}/frames/{cid}.jpg",
            "annotatedFrameUrl": f"/files/{insp_id}/frames/{cid}-outlined.jpg",
        })
    sections = build_sections(L, cracks)

    return {
        "inspection": {
            "schemaVersion": SCHEMA_VERSION,
            "id": insp_id,
            "createdAt": created_at,
            "originalVideoUrl": f"/files/{insp_id}/original.mp4",
            "processedVideoUrl": f"/files/{insp_id}/processed.mp4",
            "durationSec": round(duration_sec, 3),
            "fps": round(fps, 3),
            "speedMps": speed_mps,
            "route": {"units": "m", "points": [[float(x), float(y)] for x, y in route]},
            "routeLengthM": round(L, 3),
            "warnings": warnings,
            "source": source,
            "model": model_name,
        },
        "pipe": engine.pipe,
        "sections": sections,
        "cracks": cracks,
    }


def clear_frames(folder: Path) -> None:
    """Re-running an inspection: old stills must not survive (ids are reassigned)."""
    shutil.rmtree(folder / "frames", ignore_errors=True)

"""Build and write defects.json (contracts/defects.schema.json)."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from pipe_analysis import __version__
from pipe_analysis.models import Defect

SCHEMA_VERSION = "1.1"  # 1.1 (002-ai-expert): optional AI fields only

LIMITATIONS = [
    "All thresholds are the team's own assumptions (see config_used), not a certified standard.",
    "Crack width is approximate (from mask pixels); not converted to mm due to perspective.",
    "Defect distance is the camera position at the best frame; the crack itself is slightly ahead.",
    "Clock positions assume image up = pipe top (no camera roll).",
    "Model trained on ~20 labelled images; missed cracks are possible.",
]


def coarse_limitations(rules: dict) -> list[str]:
    off = [name for key, name in (("use_width_rules", "width"), ("use_branching_rules", "branching"))
           if not rules[key]]
    if not off:
        return []
    return [f"{' and '.join(off).capitalize()} rules disabled: masks are too coarse (e.g. hand-drawn "
            f"polygons) to measure {' or '.join(off)}; status uses position, span and orientation only."]


def _clean(obj):
    """Enums -> values, tuples -> lists, floats rounded: deterministic, JSON-ready."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, float):
        return round(obj, 4)
    if hasattr(obj, "value") and isinstance(obj.value, str):
        return obj.value
    return obj


def defect_dict(d: Defect) -> dict:
    if not d.reason:
        raise ValueError(f"{d.defect_id}: status without reason")
    return {
        "defect_id": d.defect_id, "class_name": d.class_name,
        "status": d.status, "reason": d.reason,
        "fired_rules": [asdict(fr) for fr in d.fired_rules],
        "distance_m": d.distance_m, "distance_note": d.distance_note,
        "seen_from_m": d.seen_from_m, "seen_to_m": d.seen_to_m,
        "best_frame": d.best_frame, "annotated_image": d.annotated_image,
        "best_bbox_px": d.best_obs.bbox_px if d.best_obs is not None else None,
        "observation_count": d.observation_count, "observation_ids": d.observation_ids,
        "view": d.view, "geometry": asdict(d.geometry),
        "model_score": d.model_score, "model_score_note": d.model_score_note,
        "change": asdict(d.change) if d.change else None,
        "ai_opinion": d.ai_opinion,
        "provisional": d.provisional,
        "position_source": d.position_source,
        "original_reason": d.original_reason,
    }


def images_dir(result) -> str | None:
    """Absolute folder of the original frames (lets `serve` and the chat show them)."""
    paths = [f.image_path for f in result.frames if f.image_path]
    return str(Path(paths[0]).resolve().parent) if paths else None


def build(result, artifacts: dict | None = None) -> dict:
    s = result.summary
    pipe = asdict(s)
    pipe.pop("mode")
    prev = result.previous
    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_by": f"pipe_analysis {__version__}",
        "mode": result.mode,
        "run_label": result.run_label,
        "previous_run_label": prev.get("run_label") if prev else None,
        "pipe": pipe,
        "defects": [defect_dict(d) for d in result.defects],
        "previous_only": getattr(result, "previous_only", []),
        "frames": [{
            "frame_id": f.frame_id, "distance_m": f.distance_m, "quality": f.quality,
            "quality_reason": f.quality_reason, "view": f.view, "view_source": f.view_source,
            "center_xy": f.center_xy, "center_note": f.center_note,
            "center_source": f.center_source, "ai_view": f.ai_view, "ai_centre_note": f.ai_centre_note,
        } for f in result.frames],
        "artifacts": {"images_dir": images_dir(result), **(artifacts or {})},
        "limitations": LIMITATIONS + coarse_limitations(result.cfg["rules"]) + list(getattr(result, "ai_limitations", [])),
        "warnings": result.warnings,
        "config_used": result.cfg,
    }
    return _clean(out)


def write_json(data: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

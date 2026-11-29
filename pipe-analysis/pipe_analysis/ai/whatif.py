"""What-if re-rating (FR-016): rebuild defects from defects.json, re-rate on a config copy, diff.

Nothing is stored: the served defects.json and config/thresholds.toml stay unchanged.
"""

from __future__ import annotations

import copy
from pathlib import Path

from pipe_analysis import rules, summary
from pipe_analysis.coverage import Coverage
from pipe_analysis.models import (Change, Defect, FiredRule, Frame, FrameQuality, Geometry, Mode, Observation,
                                  Status, UnverifiedStretch, ViewType)

NOTE = "what-if only — stored results and config unchanged"
GEOMETRY_FIELDS = set(Geometry.__dataclass_fields__)


class WhatIfError(ValueError):
    pass


def defects_from_json(data: dict) -> list[Defect]:
    """Rebuild the 001 Defect objects (enough for rules.rate) from a defects.json dict."""
    frames = {f["frame_id"]: f for f in data.get("frames", [])}
    out = []
    for x in data["defects"]:
        g = Geometry(**{k: v for k, v in (x.get("geometry") or {}).items() if k in GEOMETRY_FIELDS})
        quality_rule = next((fr for fr in x.get("fired_rules", []) if fr["rule_id"] == "escalate_quality"), None)
        ch = x.get("change")
        d = Defect(
            defect_id=x["defect_id"], class_name=x["class_name"], best_frame=x["best_frame"],
            view=ViewType(x["view"]), geometry=g, observation_ids=list(x.get("observation_ids", [])),
            distance_m=x.get("distance_m"), distance_note=x.get("distance_note", ""),
            seen_from_m=x.get("seen_from_m"), seen_to_m=x.get("seen_to_m"),
            model_score=x.get("model_score"), status=Status(x["status"]), reason=x["reason"],
            change=Change(**ch) if ch else None,
            fired_rules=[FiredRule(fr["rule_id"], Status(fr["level"]), fr.get("value"), fr.get("threshold"), fr["text"])
                         for fr in x.get("fired_rules", [])],
            usable=quality_rule is None, best_quality=quality_rule["value"] if quality_rule else "usable",
            center_note=(frames.get(x["best_frame"]) or {}).get("center_note"),
            annotated_image=x.get("annotated_image"),
            ai_opinion=x.get("ai_opinion"), provisional=bool(x.get("provisional", False)),
            position_source=x.get("position_source", "detected"), original_reason=x.get("original_reason"),
        )
        if x.get("best_bbox_px"):
            d.best_obs = Observation(f"{d.best_frame}#best", d.best_frame, 0, d.class_name, d.model_score, 0,
                                     list(x["best_bbox_px"]), g)
        out.append(d)
    return out


def frames_from_json(data: dict) -> list[Frame]:
    """Frame objects with image paths (from artifacts.images_dir) for case files built after the run."""
    images_dir = (data.get("artifacts") or {}).get("images_dir")
    out = []
    for f in data.get("frames", []):
        path = str(Path(images_dir) / f["frame_id"]) if images_dir else None
        out.append(Frame(frame_id=f["frame_id"], image_path=path, width=0, height=0, distance_m=f.get("distance_m"),
                         quality=FrameQuality(f.get("quality", "unknown")), quality_reason=f.get("quality_reason", ""),
                         view=ViewType(f.get("view", "unknown")), center_note=f.get("center_note")))
    return out


def _frames(data: dict) -> list[Frame]:
    return frames_from_json(data)


def _coverage(pipe: dict) -> Coverage | None:
    if pipe.get("unverified_share") is None:
        return None
    return Coverage(pipe.get("pipe_extent_m") or [0.0, 0.0], pipe.get("verified_length_m") or 0.0,
                    pipe.get("unverified_length_m") or 0.0, pipe["unverified_share"],
                    [UnverifiedStretch(**s) for s in pipe.get("unverified_stretches", [])])


def apply_overrides(cfg: dict, overrides: dict) -> dict:
    """Config copy with `rules.<key>` numbers replaced. Anything else -> WhatIfError, nothing changed."""
    if not isinstance(overrides, dict) or not overrides:
        raise WhatIfError("overrides must be a non-empty object like {\"rules.span_repair_deg\": 130}")
    new = copy.deepcopy(cfg)
    for k, v in overrides.items():
        group, _, key = str(k).partition(".")
        if group != "rules" or key not in cfg.get("rules", {}):
            raise WhatIfError(f"unknown what-if key '{k}' (only numeric rules.* keys are allowed)")
        cur = cfg["rules"][key]
        if isinstance(cur, bool) or not isinstance(cur, (int, float)):
            raise WhatIfError(f"'{k}' is a switch, not a number; what-if accepts numbers only")
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise WhatIfError(f"value for '{k}' must be a number")
        new["rules"][key] = v
    return new


def rate_all(data: dict, cfg: dict) -> tuple[list[Defect], object]:
    defects = defects_from_json(data)
    for d in defects:
        rules.rate(d, cfg)
    pipe = data["pipe"]
    summ = summary.build_summary(defects, _frames(data), Mode(data["mode"]), pipe["pipe_id"], cfg,
                                 pipe.get("diameter_mm"), _coverage(pipe), pipe.get("change_counts"))
    return defects, summ


def what_if(data: dict, overrides: dict, cfg: dict | None = None) -> dict:
    """data-model.md WhatIfResult. The base config is the run's own `config_used` unless given."""
    base = cfg if cfg is not None else data["config_used"]
    new_cfg = apply_overrides(base, overrides)
    defects, summ = rate_all(data, new_cfg)
    old = {x["defect_id"]: x for x in data["defects"]}
    changed = [{"defect_id": d.defect_id, "old_status": old[d.defect_id]["status"], "new_status": d.status.value,
                "new_reason": d.reason}
               for d in defects if d.status.value != old[d.defect_id]["status"]]
    return {
        "overrides": dict(overrides),
        "changed": changed,
        "unchanged_count": len(defects) - len(changed),
        "pipe_status": {"old": data["pipe"]["status"], "new": summ.status.value},
        "pipe_reason": summ.reason,
        "note": NOTE,
    }

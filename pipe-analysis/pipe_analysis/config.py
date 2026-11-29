"""Load config/thresholds.toml: the single source of all thresholds (Constitution III)."""

from __future__ import annotations

import tomllib
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "thresholds.toml"

REQUIRED: dict[str, set[str]] = {
    "quality": {"dark_mean", "blur_var"},
    "pipe_center": {
        "blur_kernel_frac", "dark_percentile", "center_region_frac",
        "blob_area_min_frac", "blob_area_max_frac", "ring_width_rel", "ring_contrast", "uniform_std_max",
    },
    "geometry": {
        "min_mask_px", "cluster_gap_rel", "min_branch_px",
        "orient_circ_ratio", "orient_long_ratio", "image_orient_tol_deg",
    },
    "merge": {"merge_distance_m", "merge_max_center_gap_deg", "chain_unplaced"},
    "coverage": {"frame_coverage_m", "min_gap_m", "unverified_escalate_share"},
    "rules": {
        "span_monitor_deg", "span_repair_deg", "span_urgent_deg",
        "use_width_rules", "width_monitor", "width_repair", "width_urgent",
        "use_branching_rules", "branch_arms_repair", "cluster_repair", "growth_bump_pct",
        "closeup_length_monitor", "longitudinal_long_mm",
    },
    "compare": {"unchanged_pct"},
    "classes": {"crack_names"},
    "ai": {
        "enabled", "model", "effort_opinion", "effort_chat", "borderline_band", "max_opinions_per_run",
        "neighbour_frames", "image_max_px", "crop_margin", "timeout_s", "concurrency",
        "chat_max_tool_rounds", "eval_max_frames", "eval_seed", "prompt_version",
    },
}


class ConfigError(ValueError):
    pass


def load_config(path: str | Path | None = None) -> dict:
    """Read the TOML config and check that every required key is present (and no unknown ones)."""
    path = Path(path) if path else DEFAULT_CONFIG
    with open(path, "rb") as fh:
        cfg = tomllib.load(fh)
    problems = []
    for group, keys in REQUIRED.items():
        have = set(cfg.get(group, {}))
        for k in sorted(keys - have):
            problems.append(f"{path.name}: [{group}] missing key '{k}'")
        for k in sorted(have - keys):
            problems.append(f"{path.name}: [{group}] unknown key '{k}'")
    if problems:
        raise ConfigError("\n".join(problems))
    return cfg

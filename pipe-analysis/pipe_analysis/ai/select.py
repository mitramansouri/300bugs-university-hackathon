"""Which defects get an AI second opinion (research R6, FR-005, FR-012).

Selected: requested ids, escalated defects, and defects whose measured value lies within
±borderline_band × threshold of an active rule threshold (the same thresholds the rules use).
"""

from __future__ import annotations

from pipe_analysis.models import Defect, Status, ViewType


def _checks(d: Defect, cfg: dict) -> list[tuple[str, float, float, str]]:
    """(name, value, threshold, unit) for every rule that is switched on and applies to `d`."""
    r, g = cfg["rules"], d.geometry
    out = []
    if d.view == ViewType.TUNNEL and g.span_deg is not None:
        out += [("span", g.span_deg, r[k], "°") for k in ("span_monitor_deg", "span_repair_deg", "span_urgent_deg")]
    if d.view == ViewType.TUNNEL and g.orientation == "longitudinal" and g.length_mm is not None:
        out.append(("longitudinal length", g.length_mm, r["longitudinal_long_mm"], " mm"))
    if r["use_width_rules"]:
        out += [("width", g.width_rel, r[k], "") for k in ("width_monitor", "width_repair", "width_urgent")]
    if r["use_branching_rules"]:
        out.append(("arms", g.arms, r["branch_arms_repair"], ""))
    out.append(("cluster", g.cluster_size, r["cluster_repair"], ""))
    if d.view == ViewType.CLOSE_UP:
        out.append(("close-up length", g.length_rel, r["closeup_length_monitor"], " of image"))
    return out


def _fmt(v: float, unit: str) -> str:
    if unit == "°":
        return f"{v:.0f}°"
    if isinstance(v, int) or float(v).is_integer():
        return f"{v:g}{unit}"
    return f"{v:.3g}{unit}"


def borderline(d: Defect, cfg: dict) -> tuple[float, str] | None:
    """Closest threshold within the band: (relative distance, 'borderline: span 84° vs 90° threshold')."""
    band = cfg["ai"]["borderline_band"]
    best = None
    for name, v, t, unit in _checks(d, cfg):
        if not t:
            continue
        rel = abs(v - t) / abs(t)
        if rel <= band and (best is None or rel < best[0]):
            best = (rel, f"borderline: {name} {_fmt(v, unit)} vs {_fmt(t, unit)} threshold")
    return best


def select_defects(defects: list[Defect], cfg: dict, requested_ids=()) -> tuple[list[tuple[Defect, str]],
                                                                                  list[tuple[Defect, str]]]:
    """Return (selected, skipped_over_limit), each a list of (defect, selected_because).

    Order: requested, then escalated, then borderline by distance to the threshold."""
    requested = set(requested_ids)
    ranked = []
    for i, d in enumerate(defects):
        if d.defect_id in requested:
            ranked.append(((0, 0.0, i), d, "requested"))
        elif d.status == Status.ESCALATE:
            ranked.append(((1, 0.0, i), d, "escalate"))
        elif (b := borderline(d, cfg)) is not None:
            ranked.append(((2, b[0], i), d, b[1]))
    ranked.sort(key=lambda x: x[0])
    limit = int(cfg["ai"]["max_opinions_per_run"])
    items = [(d, why) for _, d, why in ranked]
    return items[:limit], items[limit:]

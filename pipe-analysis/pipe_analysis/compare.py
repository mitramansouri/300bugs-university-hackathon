"""Compare with the previous run's defects.json -> change labels (research R14, data-model Change).

Runs BEFORE rating: growth can raise a status (rules.py growth_bump).
"""

from __future__ import annotations

from collections import Counter

from pipe_analysis.coverage import Coverage
from pipe_analysis.merge import same_place
from pipe_analysis.models import Change, Defect, Geometry, ViewType

LABELS = ["new", "grown", "unchanged", "shrunk", "not_found", "not_verified_this_run"]


def _geom(d: dict) -> Geometry:
    g = d.get("geometry") or {}
    return Geometry(clock=g.get("clock"), clock_from=g.get("clock_from"), clock_to=g.get("clock_to"),
                    span_deg=g.get("span_deg"), orientation=g.get("orientation"),
                    length_mm=g.get("length_mm"), length_px=g.get("length_px") or 0.0)


def growth_measure(prev: Geometry, cur: Geometry) -> tuple[str, float, float] | None:
    """Which value growth is measured on. Longitudinal cracks: skeleton length in px (never bumps)."""
    if cur.orientation == "longitudinal" or prev.orientation == "longitudinal":
        return "length_px", prev.length_px, cur.length_px
    if prev.span_deg is not None and cur.span_deg is not None:
        return "span_deg", prev.span_deg, cur.span_deg
    if prev.length_mm is not None and cur.length_mm is not None:
        return "length_mm", prev.length_mm, cur.length_mm
    return None


UNIT = {"span_deg": ("span", "°"), "length_mm": ("length", " mm"), "length_px": ("length", " px")}


def make_change(prev_id: str, prev: Geometry, cur: Geometry, since: str, cfg: dict) -> Change:
    m = growth_measure(prev, cur)
    if m is None or m[1] <= 0:
        return Change("unchanged", "matched previous defect; growth not measurable", prev_id)
    measure, pv, cv = m
    pct = round((cv - pv) / pv * 100.0, 1)
    name, unit = UNIT[measure]
    vals = f"({name} {pv:.0f}{unit} → {cv:.0f}{unit})"
    thr = cfg["compare"]["unchanged_pct"]
    if pct >= thr:
        label, text = "grown", f"grown {pct:.0f}% since {since} {vals}"
    elif pct <= -thr:
        label, text = "shrunk", f"shrunk {abs(pct):.0f}% since {since} {vals}, likely a measurement difference"
    else:
        label, text = "unchanged", f"unchanged since {since} {vals}"
    return Change(label, text, prev_id, measure, round(pv, 2), round(cv, 2), pct)


def compare(defects: list[Defect], previous: dict, cov: Coverage | None, cfg: dict) -> tuple[list[dict], dict]:
    """Set d.change on current defects. Returns (previous_only entries, change_counts)."""
    since = str(previous.get("run_label") or "previous run")
    prev = [p for p in previous.get("defects", []) if p.get("view") == "tunnel" and p.get("distance_m") is not None]
    pairs = []
    for i, d in enumerate(defects):
        if d.view != ViewType.TUNNEL or d.distance_m is None:
            continue
        for j, p in enumerate(prev):
            dd = abs(d.distance_m - p["distance_m"])
            if dd > cfg["merge"]["merge_distance_m"] or p.get("class_name") != d.class_name:
                continue
            match, gap = same_place(_geom(p), d.geometry, cfg["merge"]["merge_max_center_gap_deg"])
            if match:
                pairs.append((dd, gap, i, j))
    used_d, used_p = set(), set()
    for dd, gap, i, j in sorted(pairs):  # greedy nearest-first
        if i in used_d or j in used_p:
            continue
        used_d.add(i)
        used_p.add(j)
        defects[i].change = make_change(prev[j]["defect_id"], _geom(prev[j]), defects[i].geometry, since, cfg)
    for i, d in enumerate(defects):
        if i in used_d:
            continue
        if d.view != ViewType.TUNNEL:
            why = "close-up" if d.view == ViewType.CLOSE_UP else "position on pipe unknown"
            d.change = Change(None, f"not compared ({why})")
        else:
            d.change = Change("new", f"new since {since}")

    previous_only = []
    for j, p in enumerate(prev):
        if j in used_p:
            continue
        dist = p["distance_m"]
        if cov is not None and cov.is_verified(dist):
            label, text = "not_found", f"not found in this run although {dist:.1f} m was inspected with usable frames"
        else:
            label, text = "not_verified_this_run", f"not verified this run: {dist:.1f} m was not seen clearly"
        previous_only.append({"previous_defect_id": p["defect_id"], "distance_m": dist,
                              "clock": (p.get("geometry") or {}).get("clock"), "label": label, "text": text})
    counts = Counter(d.change.label for d in defects if d.change and d.change.label)
    counts.update(p["label"] for p in previous_only)
    return previous_only, {k: counts.get(k, 0) for k in LABELS}

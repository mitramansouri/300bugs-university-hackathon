"""Status rules: each rule proposes a level, the defect gets the maximum (research R12).

Every status comes with a one-line reason built from rule id, value and threshold (Constitution II).
"""

from __future__ import annotations

import re

from pipe_analysis.models import Defect, FiredRule, Status, ViewType, bump, max_status, rank

CLOSEUP_NOTE = "; position on pipe unknown (close-up view)"


def _ladder_rules(d: Defect, cfg: dict) -> list[FiredRule]:
    r, g = cfg["rules"], d.geometry
    fired: list[FiredRule] = []
    if d.view == ViewType.TUNNEL and g.span_deg is not None:
        for key, level in (("span_urgent_deg", Status.URGENT), ("span_repair_deg", Status.PLAN_REPAIR),
                           ("span_monitor_deg", Status.MONITOR)):
            if g.span_deg >= r[key]:
                kind = g.orientation or "crack"
                fired.append(FiredRule(key.removesuffix("_deg"), level, g.span_deg, r[key],
                                       f"{kind} crack spanning {g.span_deg:.0f}° ≥ {r[key]}°"))
                break
        if g.orientation == "longitudinal":
            fired.append(FiredRule("longitudinal", Status.MONITOR, "longitudinal", None,
                                   "longitudinal crack (along the pipe axis)"))
            if g.length_mm is not None and g.length_mm >= r["longitudinal_long_mm"]:
                fired.append(FiredRule("longitudinal_long", Status.PLAN_REPAIR, g.length_mm,
                                       r["longitudinal_long_mm"],
                                       f"longitudinal crack {g.length_mm:.0f} mm ≥ {r['longitudinal_long_mm']} mm"))
    for key, level in (("width_urgent", Status.URGENT), ("width_repair", Status.PLAN_REPAIR),
                       ("width_monitor", Status.MONITOR)):
        if r["use_width_rules"] and g.width_rel >= r[key]:
            fired.append(FiredRule(key, level, g.width_rel, r[key],
                                   f"relative width {g.width_rel:.3f} ≥ {r[key]} (approximate)"))
            break
    if r["use_branching_rules"] and g.arms >= r["branch_arms_repair"]:
        fired.append(FiredRule("branching_repair", Status.PLAN_REPAIR, g.arms, r["branch_arms_repair"],
                               f"branching crack with {g.arms} arms ≥ {r['branch_arms_repair']}"))
    if g.cluster_size >= r["cluster_repair"]:
        fired.append(FiredRule("cluster_repair", Status.PLAN_REPAIR, g.cluster_size, r["cluster_repair"],
                               f"{g.cluster_size} cracks close together ≥ {r['cluster_repair']}"))
    if d.view == ViewType.CLOSE_UP and g.length_rel >= r["closeup_length_monitor"]:
        fired.append(FiredRule("closeup_length_monitor", Status.MONITOR, g.length_rel,
                               r["closeup_length_monitor"],
                               f"crack length {g.length_rel:.2f} of image diagonal ≥ {r['closeup_length_monitor']}"))
    return fired


def is_crack(class_name: str, cfg: dict) -> bool:
    return class_name.strip().lower() in {n.lower() for n in cfg["classes"]["crack_names"]}


def _escalations(d: Defect, cfg: dict) -> list[FiredRule]:
    esc: list[FiredRule] = []
    if not is_crack(d.class_name, cfg):
        esc.append(FiredRule("escalate_unknown_class", Status.ESCALATE, d.class_name, None,
                             f"'{d.class_name}' is not a crack: outside the crack rules, needs human review"))
    if d.view == ViewType.UNKNOWN:
        why = d.center_note or "view type unknown"
        esc.append(FiredRule("escalate_center", Status.ESCALATE, None, None,
                             f"position on pipe unknown ({why})"))
    if not d.usable:
        esc.append(FiredRule("escalate_quality", Status.ESCALATE, d.best_quality, None,
                             f"seen only on low-quality frames ({d.best_quality})"))
    return esc


def _join(level: Status, rules: list[FiredRule]) -> str:
    """Show the rules that produced `level` (at most 2); count the rest as '(+N more)'."""
    top = [fr for fr in rules if fr.level == level] or rules
    shown = "; ".join(fr.text for fr in top[:2])
    rest = len(rules) - min(len(top), 2)
    more = f" (+{rest} more)" if rest > 0 else ""
    return f"{level.value.upper()}: {shown}{more}"


def ok_reason(d: Defect, cfg: dict) -> str:
    r, g = cfg["rules"], d.geometry
    parts = []
    if d.view == ViewType.TUNNEL and g.span_deg is not None:
        parts.append(f"span {round(g.span_deg, 1):g}° < {r['span_monitor_deg']}°")
    elif d.view == ViewType.CLOSE_UP:
        parts.append(f"length {g.length_rel:.2f} < {r['closeup_length_monitor']} of image")
    if r["use_width_rules"]:
        parts.append(f"width {g.width_rel:.3f} < {r['width_monitor']}")
    else:
        parts.append("width not assessed")
    parts.append("no branching" if r["use_branching_rules"] else "branching not assessed")
    kind = "hairline crack" if r["use_width_rules"] else "small crack"
    return f"OK: {kind}, " + ", ".join(parts) + " — acceptable, no action"


def growth_bump_applies(d: Defect, cfg: dict) -> bool:
    """Growth >= growth_bump_pct since the previous run, measured on span/circumferential length
    (never on longitudinal cracks), and only when the previous value is > 0."""
    c = d.change
    return (c is not None and c.label == "grown" and c.measure in ("span_deg", "length_mm")
            and (c.previous_value or 0) > 0 and c.growth_pct is not None
            and c.growth_pct >= cfg["rules"]["growth_bump_pct"])


def rate(d: Defect, cfg: dict) -> None:
    """Set d.status, d.reason and d.fired_rules (max of rules, then the growth bump)."""
    esc = _escalations(d, cfg)
    if esc:
        d.status, d.fired_rules, d.reason = Status.ESCALATE, esc, _join(Status.ESCALATE, esc)
    else:
        fired = sorted(_ladder_rules(d, cfg), key=lambda fr: -rank(fr.level))
        d.fired_rules = fired
        if not fired:
            d.status, d.reason = Status.OK, ok_reason(d, cfg)
        else:
            d.status = max_status([fr.level for fr in fired])
            d.reason = _join(d.status, fired)
        if growth_bump_applies(d, cfg):
            base, new = d.status, bump(d.status)
            thr = cfg["rules"]["growth_bump_pct"]
            d.fired_rules.insert(0, FiredRule("growth_bump", new, d.change.growth_pct, thr,
                                              f"grown {d.change.growth_pct:.0f}% ≥ {thr}% since previous inspection"))
            base_core = re.sub(r" \(\+\d+ more\)", "", d.reason.split(": ", 1)[1].split(" — ")[0])
            d.status = new
            d.reason = (f"{new.value.upper()}: {base_core} ({base.value.replace('_', ' ')}), "
                        f"raised one level: {d.change.text}")
    if d.view == ViewType.CLOSE_UP:
        d.reason += CLOSEUP_NOTE

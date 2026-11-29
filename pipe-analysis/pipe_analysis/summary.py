"""Pipe summary (data-model.md PipeSummary.status).

Worst defect status by ladder. `escalate` (escalated defects, or > unverified_escalate_share of
the pipe unverified) wins unless an urgent defect exists; then the status is urgent and the
reason also mentions what needs review.
"""

from __future__ import annotations

from pipe_analysis.coverage import Coverage
from pipe_analysis.models import (ALL_STATUSES, Defect, Frame, FrameQuality, Mode, PipeSummary,
                                  Status, rank)

CAUSE_TEXT = {
    "too_dark": "too dark", "blurred": "blurred", "quality_unknown": "image missing",
    "pipe_center_not_found": "pipe center not found", "no_frames": "no frames",
    "no_distance": "no distance",
}


def _core(reason: str) -> str:
    """Reason without the 'LEVEL: ' prefix."""
    return reason.split(": ", 1)[1] if ": " in reason else reason


def coverage_text(cov: Coverage) -> str:
    if not cov.stretches and cov.unverified_m < 0.05:
        return "whole pipe verified"
    parts = [f"{CAUSE_TEXT.get(s.cause, s.cause)}, {s.from_m:.1f}–{s.to_m:.1f} m" for s in cov.stretches[:2]]
    more = f", +{len(cov.stretches) - 2} more" if len(cov.stretches) > 2 else ""
    where = f" ({'; '.join(parts)}{more})" if parts else ""
    return f"{cov.unverified_m:.1f} m ({cov.share:.0%}) of pipe unverified{where}"


def build_summary(defects: list[Defect], frames: list[Frame], mode: Mode, pipe_id: str,
                  cfg: dict, diameter_mm: float | None = None, cov: Coverage | None = None,
                  change_counts: dict[str, int] | None = None) -> PipeSummary:
    counts = {s.value: 0 for s in ALL_STATUSES}
    for d in defects:
        counts[d.status.value] += 1
    usable = sum(1 for f in frames if f.quality == FrameQuality.USABLE)
    ladder = [d for d in defects if d.status != Status.ESCALATE]
    escalated = [d for d in defects if d.status == Status.ESCALATE]
    worst = max(ladder, key=lambda d: (rank(d.status), -(d.distance_m or 0.0)), default=None)
    too_little_seen = cov is not None and cov.share > cfg["coverage"]["unverified_escalate_share"]

    def describe(d: Defect) -> str:
        at = f" at {d.distance_m:.1f} m" if d.distance_m is not None else f" ({d.best_frame})"
        return f"{d.defect_id} {_core(d.reason)}{at}"

    review = []
    if escalated:
        review.append(f"{len(escalated)} defect(s) need human review")
    if too_little_seen:
        review.append(f"more than {cfg['coverage']['unverified_escalate_share']:.0%} of pipe unverified")

    if worst is not None and worst.status == Status.URGENT:
        status, reason = Status.URGENT, f"URGENT: {describe(worst)}"
        if review:
            reason += "; also " + ", ".join(review)
    elif review:
        status = Status.ESCALATE
        reason = "ESCALATE: " + ", ".join(review)
        if escalated:
            reason += f", e.g. {describe(escalated[0])}"
    elif worst is not None and worst.status != Status.OK:
        status, reason = worst.status, f"{worst.status.value.upper()}: {describe(worst)}"
    elif worst is not None:
        status, reason = Status.OK, f"OK: only acceptable hairline cracks found ({len(defects)}), no action"
    else:
        status, reason = Status.OK, f"OK: no cracks found in {usable} usable frame(s)"
    if cov is not None:
        reason += "; " + coverage_text(cov)

    return PipeSummary(
        pipe_id=pipe_id, mode=mode, status=status, reason=reason, defect_counts=counts,
        frames_total=len(frames), frames_usable=usable, diameter_mm=diameter_mm,
        pipe_extent_m=cov.extent if cov else None,
        verified_length_m=cov.verified_m if cov else None,
        unverified_length_m=cov.unverified_m if cov else None,
        unverified_share=cov.share if cov else None,
        unverified_stretches=cov.stretches if cov else [],
        change_counts=change_counts,
    )


AI_COUNT_KEYS = ["agree", "disagree", "cannot_tell", "not_requested", "unavailable", "skipped_limit", "no_image"]


def ai_summary(defects: list[Defect], model: str) -> dict:
    """data-model.md PipeSummary.ai_summary: counts by verdict (done) or request status, disagreements."""
    counts = {k: 0 for k in AI_COUNT_KEYS}
    disagreements = []
    for d in defects:
        op = d.ai_opinion or {}
        key = op.get("verdict") if op.get("status") == "done" else op.get("status", "not_requested")
        counts[key] = counts.get(key, 0) + 1
        if op.get("status") == "done" and op.get("verdict") == "disagree":
            disagreements.append({"defect_id": d.defect_id, "rule_status": d.status.value,
                                  "suggested_status": op.get("suggested_status")})
    return {"counts": counts, "disagreements": disagreements,
            "provisional_count": sum(1 for d in defects if d.provisional),
            "escalations_recovered": 0, "model": model}


def ai_line(ai: dict) -> str:
    """One line for summary.txt / the demo story."""
    c = ai["counts"]
    parts = [f"{c[k]} {k.replace('_', ' ')}" for k in AI_COUNT_KEYS if c.get(k)]
    dis = "; ".join(f"{x['defect_id']} rules {x['rule_status']} vs AI {x['suggested_status'] or 'other'}"
                    for x in ai["disagreements"])
    return (f"AI second opinion ({ai['model']}, not a decision): " + ", ".join(parts)
            + (f" — disagreements: {dis}" if dis else ""))

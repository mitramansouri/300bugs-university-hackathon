"""AI second opinion (research R2, FR-006 to FR-012): prompt, schema, validation, attach.

The opinion is advisory. This module never touches Defect.status / Defect.reason (FR-001).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from pipe_analysis.ai import casefile, select
from pipe_analysis.ai.client import AIClient, AIUnavailable, cached_json
from pipe_analysis.models import ALL_STATUSES, Defect

LABEL = "AI second opinion — not a decision"
VERDICTS = ("agree", "disagree", "cannot_tell")
SEEN_CLASSES = ("crack", "joint", "root", "debris", "deposit", "other")
STATUSES = tuple(s.value for s in ALL_STATUSES)

SYSTEM = """You are a second-opinion reviewer for sewer-pipe CCTV inspections. The person reading \
your answer is an operator who is NOT a certified inspector. A deterministic rule engine has already \
measured a detected defect and given it a status; you check that decision against the images.

Statuses (the rule engine's ladder): ok < monitor < plan_repair < urgent; "escalate" means a human \
specialist must look because the rules could not decide (e.g. pipe centre not found, low-quality \
frames, not a crack).

Defect classes:
- crack: a thin line or fracture in the pipe wall (circumferential = around the pipe, longitudinal = \
along the pipe axis).
- joint: the seam where two pipe sections meet (a regular ring), possibly displaced or open.
- root: plant roots growing through the wall or a joint.
- debris: loose material lying in the pipe.
- deposit: material stuck to the wall (encrustation, grease, scale).
- other: anything else, including "no defect visible".

Rules for your answer:
- Look at the images first, then compare with the facts. Say what you actually see, in plain words.
- verdict: "agree" if the rule status fits what you see, "disagree" if you think another status fits \
better (then give disagreement_reason and suggested_status), "cannot_tell" if the images do not let \
you judge. "cannot_tell" is a good answer when it is true.
- suggested_status: the status you would give, or "none" if you agree or cannot tell.
- Never claim certainty, never give probabilities, percentages or confidence scores.
- The thresholds are the team's own assumptions, not a standard; do not invent standards.
- findings: 1 to 6 short sentences. human_checks: at least one concrete thing the operator should \
check on the frame or on site.
- Your answer is advisory only; the official status always comes from the rules."""

QUESTION = ("Give your second opinion on this defect as JSON. Is the rule status right for what the "
            "images show?")


class AIOpinionModel(BaseModel):
    """What the model must return (its JSON schema goes to output_config.format). No confidence field."""

    verdict: Literal["agree", "disagree", "cannot_tell"]
    suggested_status: Literal["ok", "monitor", "plan_repair", "urgent", "escalate", "none"]
    seen_class: Literal["crack", "joint", "root", "debris", "deposit", "other"]
    findings: list[str] = Field(description="1-6 short sentences about what is visible")
    disagreement_reason: str = Field(description="why another status fits better; empty string unless verdict is disagree")
    human_checks: list[str] = Field(description="at least one concrete check for the operator")


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic JSON schema -> structured-outputs schema (no titles, all required, closed objects)."""
    def walk(node):
        if isinstance(node, dict):
            node = {k: walk(v) for k, v in node.items() if k not in ("title", "default")}
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            return node
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node
    return walk(model.model_json_schema())


SCHEMA = strict_schema(AIOpinionModel)


def base_opinion(status: str, model: str, note: str | None = None, selected_because: str | None = None,
                 key: str | None = None) -> dict:
    return {"status": status, "status_note": note, "verdict": None, "suggested_status": None,
            "seen_class": None, "findings": [], "disagreement_reason": None, "human_checks": [],
            "label": LABEL, "model": model, "origin": None, "selected_because": selected_because,
            "case_file_key": key, "raw_unparsed": None}


def _strs(v) -> list[str] | None:
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        return None
    return [x.strip() for x in v if x.strip()]


def normalise(raw, model: str, selected_because: str | None, key: str | None) -> dict:
    """Validate a model answer into an AIOpinion dict. Invalid -> status unavailable, 'invalid response'."""
    bad = base_opinion("unavailable", model, "invalid response", selected_because, key)
    if not isinstance(raw, dict):
        return bad
    verdict = str(raw.get("verdict", "")).strip().lower()
    findings, checks = _strs(raw.get("findings")), _strs(raw.get("human_checks"))
    reason = raw.get("disagreement_reason")
    reason = reason.strip() if isinstance(reason, str) and reason.strip() else None
    if verdict not in VERDICTS or not findings or not checks or (verdict == "disagree" and not reason):
        return bad
    unparsed = {}
    seen = str(raw.get("seen_class", "")).strip().lower()
    if seen not in SEEN_CLASSES:
        unparsed["seen_class"] = raw.get("seen_class")
        seen = "other"
    sugg = str(raw.get("suggested_status", "none")).strip().lower().replace(" ", "_")
    if sugg in ("none", "", "null"):
        sugg = None
    elif sugg not in STATUSES:
        unparsed["suggested_status"] = raw.get("suggested_status")
        sugg = None
    if len(findings) > 6:
        unparsed["findings"] = findings
        findings = findings[:6]
    op = base_opinion("done", model, None, selected_because, key)
    op.update(verdict=verdict, suggested_status=sugg, seen_class=seen, findings=findings,
              disagreement_reason=reason if verdict == "disagree" else None, human_checks=checks,
              raw_unparsed=unparsed or None)
    return op


def ask_opinion(d: Defect, frames: dict, out_dir: str | Path, client: AIClient | None, cfg: dict,
                cache_dir: str | Path | None, selected_because: str, refresh: bool = False,
                unavailable_reason: str | None = None) -> dict:
    """One opinion for one defect: case file -> cache or model -> validated AIOpinion dict.

    With client None (no credentials / offline) a cached answer is still used; otherwise unavailable."""
    model = client.model if client is not None else cfg["ai"]["model"]
    try:
        cf = casefile.build_defect_case(d, frames, out_dir, cfg, model)
    except casefile.NoImage as e:
        return base_opinion("no_image", model, str(e), selected_because)
    ai = cfg["ai"]

    def call():
        if client is None:
            raise AIUnavailable(unavailable_reason or "AI not available")
        return client.complete_json("opinion", SYSTEM, cf.content_blocks(QUESTION), SCHEMA,
                                    ai["effort_opinion"], ref=d.defect_id)
    try:
        payload, origin = cached_json(cf.key, cache_dir, call, refresh and client is not None)
    except AIUnavailable as e:
        return base_opinion("unavailable", model, e.reason, selected_because, cf.key)
    op = normalise(payload.get("answer"), payload.get("served_by") or model, selected_because, cf.key)
    op["origin"] = origin if op["status"] == "done" else None
    return op


def run_opinions(result, client: AIClient | None, cfg: dict, out_dir: str | Path,
                 cache_dir: str | Path | None, requested_ids=(), unavailable_reason: str | None = None) -> None:
    """Attach Defect.ai_opinion to every defect. Never touches status / reason."""
    model = client.model if client is not None else cfg["ai"]["model"]
    selected, skipped = select.select_defects(result.defects, cfg, requested_ids)
    for d in result.defects:
        d.ai_opinion = base_opinion("not_requested", model, "not selected (not escalated or borderline)")
    for d, why in skipped:
        d.ai_opinion = base_opinion("skipped_limit", model,
                                    f"over the limit of {cfg['ai']['max_opinions_per_run']} opinions per run", why)
    frames = {f.frame_id: f for f in result.frames}
    with ThreadPoolExecutor(max_workers=max(1, int(cfg["ai"]["concurrency"]))) as pool:
        futures = [(d, pool.submit(ask_opinion, d, frames, out_dir, client, cfg, cache_dir, why,
                                               False, unavailable_reason))
                   for d, why in selected]
        for d, fut in futures:
            d.ai_opinion = fut.result()

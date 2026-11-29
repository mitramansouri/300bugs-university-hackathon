"""Chat tools (FR-014 to FR-017): thin, read-only lookups over one analysed run.

Each tool returns ToolOutcome(content for the model, one-line summary for the UI, frame ref or None).
The same RunContext also serves the HTTP API (frames, defects, opinions).
"""

from __future__ import annotations

import base64
import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import cv2

from pipe_analysis.ai import whatif
from pipe_analysis.ai.casefile import _png, crop_image
from pipe_analysis.config import DEFAULT_CONFIG

FRAME_KINDS = ("original", "annotated", "crop")

# fired rule id -> [rules] config key holding its threshold
RULE_KEYS = {
    "span_monitor": "span_monitor_deg", "span_repair": "span_repair_deg", "span_urgent": "span_urgent_deg",
    "width_monitor": "width_monitor", "width_repair": "width_repair", "width_urgent": "width_urgent",
    "branching_repair": "branch_arms_repair", "cluster_repair": "cluster_repair",
    "growth_bump": "growth_bump_pct", "closeup_length_monitor": "closeup_length_monitor",
    "longitudinal_long": "longitudinal_long_mm",
}
RULE_TEXT = {
    "longitudinal": "A crack along the pipe axis is always at least MONITOR (no threshold).",
    "escalate_unknown_class": "Anything that is not a crack class is outside the crack rules and goes to a human.",
    "escalate_center": "When the pipe centre (far end) is not found, the position on the pipe is unknown, so the "
                       "defect goes to a human.",
    "escalate_quality": "A defect seen only on too-dark or blurred frames goes to a human.",
}


@dataclass
class ToolOutcome:
    content: str | list[dict]
    summary: str
    ok: bool = True
    frame: dict | None = None


@dataclass
class RunContext:
    """One served run: out/<run>/defects.json plus the config file (for assumption notes)."""

    out_dir: Path
    data: dict
    cfg: dict
    config_path: Path = DEFAULT_CONFIG
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @classmethod
    def load(cls, out_dir, cfg: dict, config_path=None) -> "RunContext":
        out_dir = Path(out_dir)
        data = json.loads((out_dir / "defects.json").read_text(encoding="utf-8"))
        return cls(out_dir, data, cfg, Path(config_path) if config_path else DEFAULT_CONFIG)

    def defect(self, defect_id: str) -> dict | None:
        return next((d for d in self.data["defects"] if d["defect_id"] == defect_id), None)

    def frame(self, frame_id: str) -> dict | None:
        return next((f for f in self.data["frames"] if f["frame_id"] == frame_id), None)

    def save(self) -> None:
        """Write defects.json back (used only to store requested AI opinions)."""
        from pipe_analysis.io_output import write_json
        write_json(self.data, self.out_dir / "defects.json")

    # ------------------------------------------------------------ images

    def image_path(self, frame_id: str) -> Path | None:
        d = self.data.get("artifacts", {}).get("images_dir")
        p = Path(d) / frame_id if d else None
        return p if p is not None and p.is_file() else None

    def frame_png(self, frame_id: str, kind: str = "original", defect_id: str | None = None) -> bytes | None:
        max_px = self.cfg["ai"]["image_max_px"]
        if kind == "annotated":
            p = self.out_dir / "annotated" / (Path(frame_id).stem + ".png")
            img = cv2.imread(str(p)) if p.is_file() else None
            return _png(img, max_px) if img is not None else None
        src = self.image_path(frame_id)
        img = cv2.imread(str(src)) if src else None
        if img is None:
            return None
        if kind == "crop":
            d = self.defect(defect_id) if defect_id else None
            if not d or not d.get("best_bbox_px") or d["best_frame"] != frame_id:
                return None
            img = crop_image(img, d["best_bbox_px"], self.cfg["ai"]["crop_margin"])
        return _png(img, max_px)


def frame_url(frame_id: str, kind: str, defect_id: str | None = None) -> str:
    url = f"/api/frames/{quote(frame_id)}?kind={kind}"
    return url + (f"&defect={quote(defect_id)}" if defect_id else "")


# ---------------------------------------------------------------- tool definitions


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _nullable_enum(values: list[str], description: str) -> dict:
    return {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}], "description": description}


NULLABLE_STATUS = _nullable_enum(["ok", "monitor", "plan_repair", "urgent", "escalate"], "status filter or null")
DEFECT_ID = {"type": "string", "description": "defect id like D-002"}

TOOLS = [
    {"name": "list_defects", "strict": True,
     "description": "List the defects of this run with id, position, rule status, change label and AI verdict. "
                    "Filter by status and/or change label, or pass null for all.",
     "input_schema": _obj({"status": NULLABLE_STATUS,
                           "change": _nullable_enum(["new", "grown", "unchanged", "shrunk"],
                                                    "change label filter or null")})},
    {"name": "get_defect", "strict": True,
     "description": "All facts about one defect: measurements, fired rules with thresholds, reason, change "
                    "since the previous inspection.",
     "input_schema": _obj({"defect_id": DEFECT_ID})},
    {"name": "view_frame", "strict": True,
     "description": "Look at the best frame of a defect. kind: 'annotated' (rule outlines and reasons), "
                    "'original' (unannotated) or 'crop' (close-up around the mask). The operator sees it too.",
     "input_schema": _obj({"defect_id": DEFECT_ID,
                           "kind": {"type": "string", "enum": list(FRAME_KINDS)}})},
    {"name": "get_coverage", "strict": True,
     "description": "Pipe summary: overall status and reason, defect counts, verified vs unverified "
                    "stretches and why they are unverified.",
     "input_schema": _obj({})},
    {"name": "get_comparison", "strict": True,
     "description": "Comparison with the previous inspection: change of one defect (or of all when null), "
                    "plus previous defects not found this time.",
     "input_schema": _obj({"defect_id": {"anyOf": [{"type": "string"}, {"type": "null"}], "description": "defect id or null for all"}})},
    {"name": "explain_rule", "strict": True,
     "description": "Explain one rule: what it checks, its threshold and the team's note on where the "
                    "threshold comes from. rule_id is a fired rule id (e.g. span_repair, growth_bump) or a "
                    "[rules] config key (e.g. span_repair_deg).",
     "input_schema": _obj({"rule_id": {"type": "string"}})},
    {"name": "what_if", "strict": True,
     "description": "Re-rate all defects with changed rule thresholds and report which statuses and the pipe "
                    "status would change. Only numeric [rules] keys, e.g. key 'rules.span_repair_deg'. "
                    "Nothing is stored.",
     "input_schema": _obj({"overrides": {"type": "array", "items": _obj({
         "key": {"type": "string", "description": "e.g. rules.span_repair_deg"},
         "value": {"type": "number"}})}})},
    {"name": "get_ai_opinion", "strict": True,
     "description": "The stored AI second opinion on one defect (advisory, not a decision), if any.",
     "input_schema": _obj({"defect_id": DEFECT_ID})},
]


# ---------------------------------------------------------------- helpers


def _where(d: dict) -> str:
    g = d.get("geometry") or {}
    parts = [f"{d['distance_m']:.1f} m" if d.get("distance_m") is not None else d["best_frame"]]
    if g.get("clock") is not None:
        parts.append(f"{g['clock']:g} o'clock")
    return ", ".join(parts)


def _ai_short(op: dict | None) -> str | None:
    if not op or op.get("status") != "done":
        return None
    v = op["verdict"]
    return f"{v} → {op['suggested_status']}" if v == "disagree" and op.get("suggested_status") else v


def _row(d: dict) -> dict:
    g = d.get("geometry") or {}
    ch = d.get("change") or {}
    return {"defect_id": d["defect_id"], "class_name": d["class_name"], "where": _where(d),
            "span_deg": g.get("span_deg"), "orientation": g.get("orientation"),
            "status": d["status"], "change": ch.get("label"), "ai_opinion": _ai_short(d.get("ai_opinion")),
            "provisional": d.get("provisional", False)}


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False, indent=1)


def assumption_notes(config_path: Path) -> dict[str, str]:
    """{key: comment} from `key = value  # ASSUMPTION: ...` lines of thresholds.toml."""
    notes = {}
    for line in Path(config_path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*([A-Za-z_]+)\s*=\s*[^#]*#\s*(.+)$", line)
        if m:
            notes[m.group(1)] = m.group(2).strip()
    return notes


# ---------------------------------------------------------------- dispatch


class Tools:
    def __init__(self, ctx: RunContext):
        self.ctx = ctx
        self.definitions = TOOLS

    def run(self, name: str, args: dict) -> ToolOutcome:
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            return ToolOutcome(f"unknown tool {name}", f"unknown tool {name}", ok=False)
        try:
            return fn(**(args or {}))
        except (TypeError, KeyError, ValueError) as e:
            return ToolOutcome(f"error: {e}", f"{name} failed: {e}", ok=False)

    def _defect_or_error(self, defect_id: str):
        d = self.ctx.defect(defect_id)
        if d is None:
            ids = ", ".join(x["defect_id"] for x in self.ctx.data["defects"])
            raise ValueError(f"no defect {defect_id} in this analysis (known: {ids})")
        return d

    def t_list_defects(self, status=None, change=None) -> ToolOutcome:
        rows = [_row(d) for d in self.ctx.data["defects"]
                if (status is None or d["status"] == status)
                and (change is None or (d.get("change") or {}).get("label") == change)]
        summary = (f"{len(rows)} defects: " + ", ".join(f"{r['defect_id']} {r['status']}" for r in rows)
                   if rows else "no defects match")
        return ToolOutcome(_json({"defects": rows, "filter": {"status": status, "change": change}}), summary)

    def t_get_defect(self, defect_id: str) -> ToolOutcome:
        d = self._defect_or_error(defect_id)
        g = d.get("geometry") or {}
        facts = {k: d.get(k) for k in ("defect_id", "class_name", "status", "reason", "distance_m", "distance_note",
                                        "seen_from_m", "seen_to_m", "view", "best_frame", "observation_count",
                                        "change", "provisional", "position_source", "original_reason")}
        facts["fired_rules"] = d.get("fired_rules")
        facts["measurements"] = {k: g.get(k) for k in ("clock", "clock_from", "clock_to", "span_deg", "orientation",
                                                        "length_rel", "length_mm", "width_rel", "arms",
                                                        "cluster_size")}
        facts["ai_opinion"] = _ai_short(d.get("ai_opinion"))
        facts["note"] = "thresholds are the team's own assumptions, not a standard"
        ch = (d.get("change") or {}).get("label")
        span = f", span {g['span_deg']:.0f}°" if g.get("span_deg") is not None else ""
        summary = f"{d['defect_id']} {_where(d)}{span}, {d['status']}" + (f" ({ch})" if ch else "")
        return ToolOutcome(_json(facts), summary)

    def t_view_frame(self, defect_id: str, kind: str = "annotated") -> ToolOutcome:
        d = self._defect_or_error(defect_id)
        if kind not in FRAME_KINDS:
            raise ValueError(f"kind must be one of {FRAME_KINDS}")
        png = self.ctx.frame_png(d["best_frame"], kind, defect_id)
        if png is None:
            return ToolOutcome(f"{kind} image of {defect_id} not available", f"no {kind} image for {defect_id}",
                               ok=False)
        frame = {"frame_id": d["best_frame"], "defect_id": defect_id,
                 "url": frame_url(d["best_frame"], kind, defect_id if kind == "crop" else None), "kind": kind}
        content = [{"type": "text", "text": f"{kind} best frame {d['best_frame']} of {defect_id} "
                                            "(the operator is shown the same image)"},
                   {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                "data": base64.standard_b64encode(png).decode()}}]
        return ToolOutcome(content, f"showing {kind} frame {d['best_frame']}", frame=frame)

    def t_get_coverage(self) -> ToolOutcome:
        p = self.ctx.data["pipe"]
        keys = ("pipe_id", "status", "reason", "defect_counts", "frames_total", "frames_usable", "pipe_extent_m",
                "verified_length_m", "unverified_length_m", "unverified_share", "unverified_stretches",
                "change_counts")
        facts = {k: p.get(k) for k in keys}
        facts["run_label"] = self.ctx.data.get("run_label")
        facts["previous_run_label"] = self.ctx.data.get("previous_run_label")
        share = p.get("unverified_share")
        cov = f", {share:.0%} unverified" if share is not None else ""
        return ToolOutcome(_json(facts), f"pipe {p['status']}{cov}")

    def t_get_comparison(self, defect_id=None) -> ToolOutcome:
        data = self.ctx.data
        defs = [self._defect_or_error(defect_id)] if defect_id else data["defects"]
        facts = {"previous_run_label": data.get("previous_run_label"), "run_label": data.get("run_label"),
                 "changes": [{"defect_id": d["defect_id"], **(d.get("change") or {"label": None})} for d in defs],
                 "previous_only": data.get("previous_only", []) if not defect_id else []}
        if not data.get("previous_run_label"):
            return ToolOutcome(_json(facts) + "\nNo previous inspection was compared in this analysis.",
                               "no previous inspection")
        labels = [f"{c['defect_id']} {c.get('label') or '—'}" for c in facts["changes"]]
        return ToolOutcome(_json(facts), ", ".join(labels) + (f", {len(facts['previous_only'])} previous only"
                                                              if facts["previous_only"] else ""))

    def t_explain_rule(self, rule_id: str) -> ToolOutcome:
        rules_cfg = self.ctx.data["config_used"]["rules"]
        key = RULE_KEYS.get(rule_id, rule_id)
        notes = assumption_notes(self.ctx.config_path)
        if rule_id in RULE_TEXT:
            return ToolOutcome(_json({"rule_id": rule_id, "explanation": RULE_TEXT[rule_id]}), f"{rule_id}: no threshold")
        if key not in rules_cfg:
            raise ValueError(f"unknown rule '{rule_id}'; known: {', '.join(list(RULE_KEYS) + list(RULE_TEXT))}")
        facts = {"rule_id": rule_id, "config_key": f"rules.{key}", "threshold": rules_cfg[key],
                 "note": notes.get(key, "team assumption, not a standard"),
                 "status_ladder": "ok < monitor < plan_repair < urgent; the defect gets the highest fired level"}
        return ToolOutcome(_json(facts), f"rules.{key} = {rules_cfg[key]} (team assumption)")

    def t_what_if(self, overrides) -> ToolOutcome:
        if isinstance(overrides, list):
            overrides = {o["key"]: o["value"] for o in overrides}
        try:
            res = whatif.what_if(self.ctx.data, overrides)
        except whatif.WhatIfError as e:
            return ToolOutcome(f"error: {e}", f"what-if rejected: {e}", ok=False)
        ch = "; ".join(f"{c['defect_id']} {c['old_status']} → {c['new_status']}" for c in res["changed"])
        ps = res["pipe_status"]
        pipe = f"pipe {ps['old']} → {ps['new']}" if ps["old"] != ps["new"] else f"pipe stays {ps['old']}"
        summary = f"{len(res['changed'])} change(s)" + (f": {ch}" if ch else "") + f"; {pipe}"
        return ToolOutcome(_json(res), summary)

    def t_get_ai_opinion(self, defect_id: str) -> ToolOutcome:
        d = self._defect_or_error(defect_id)
        op = d.get("ai_opinion")
        if not op or op.get("status") != "done":
            st = (op or {}).get("status", "not_requested")
            return ToolOutcome(_json({"defect_id": defect_id, "status": st, "note": (op or {}).get("status_note")}),
                               f"no AI opinion for {defect_id} ({st})")
        return ToolOutcome(_json({k: op[k] for k in ("verdict", "suggested_status", "seen_class", "findings",
                                                       "disagreement_reason", "human_checks", "label", "model")}),
                           f"{defect_id}: AI {_ai_short(op)}")

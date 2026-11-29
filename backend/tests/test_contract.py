"""An assembled result matches the v2 inspection contract (inspection.schema.json next to this file)."""
import json
from pathlib import Path

from app.pipeline.analysis import EngineResult
from app.pipeline.assemble import build_inspection

SCHEMA = json.loads((Path(__file__).resolve().parent / "inspection.schema.json").read_text(encoding="utf-8"))


def _resolve(sub: dict) -> dict:
    ref = sub.get("$ref")
    return SCHEMA["$defs"][ref.rsplit("/", 1)[1]] if ref else sub


def problems(obj, schema: dict, path: str) -> list[str]:
    schema = _resolve(schema)
    out = []
    if "enum" in schema and obj not in schema["enum"]:
        out.append(f"{path}: {obj!r} not in {schema['enum']}")
    if "const" in schema and obj != schema["const"]:
        out.append(f"{path}: {obj!r} != {schema['const']!r}")
    if isinstance(obj, dict):
        out += [f"{path}.{k}" for k in schema.get("required", []) if k not in obj]
        for key, sub in schema.get("properties", {}).items():
            if key in obj:
                out += problems(obj[key], sub, f"{path}.{key}")
    if isinstance(obj, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(obj):
            out += problems(item, schema["items"], f"{path}[{i}]")
    return out


def _engine() -> EngineResult:
    base = {"firedRules": [{"ruleId": "span_repair", "level": "plan_repair", "text": "crack spanning 95° ≥ 90°"}],
            "annotatedImage": None}
    return EngineResult(
        pipe={"status": "plan_repair", "reason": "PLAN_REPAIR: D-001", "verifiedLengthM": 4.0, "unverifiedLengthM": 1.0,
              "unverifiedShare": 0.2, "limitations": ["Thresholds are assumptions."], "engine": "pipe_analysis 0.1.0",
              "unverifiedStretches": [{"fromM": 3.0, "toM": 4.0, "lengthM": 1.0, "cause": "too_dark", "causeText": "too dark"}]},
        defects=[
            {**base, "defectId": "D-001", "timeSec": 1.4, "startSec": 1.0, "endSec": 2.0, "confidence": 0.9,
             "status": "plan_repair", "reason": "PLAN_REPAIR: crack spanning 95° ≥ 90°", "clock": 3.0, "clockFrom": 2.0,
             "clockTo": 4.5, "spanDeg": 95.0, "orientation": "circumferential", "positionNote": None},
            {**base, "defectId": "D-002", "timeSec": 5.2, "startSec": 5.0, "endSec": 5.6, "confidence": 0.55,
             "status": "escalate", "reason": "ESCALATE: position on pipe unknown", "clock": None, "clockFrom": None,
             "clockTo": None, "spanDeg": None, "orientation": None, "positionNote": "pipe center not found"},
        ],
        warnings=[],
    )


def test_assembled_result_matches_contract(tmp_path):
    data = build_inspection(
        insp_id="t1", folder=tmp_path, created_at="2026-11-28T00:00:00Z", fps=15, duration_sec=10,
        speed_mps=0.5, route=[(0, 0), (5, 0)], engine=_engine(), source="processed", model_name="mock",
    )
    assert problems(data, SCHEMA, "$") == []
    assert [c["id"] for c in data["cracks"]] == ["C1", "C2"]
    c1, c2 = data["cracks"]
    assert c1["distanceM"] == 0.7 and c1["point"] == [0.7, 0.0] and c1["lengthCm"] == 50
    assert c1["annotatedFrameUrl"] == "/files/t1/frames/C1-outlined.jpg"
    assert c2["needsReview"] is True and c1["needsReview"] is False
    assert data["inspection"]["warnings"] == []  # 0.5 m/s x 10 s = 5 m = route length
    assert [s["status"] for s in data["sections"]] == ["plan_repair", "escalate", "ok"]  # C2 at 2.6 m
    assert "action" not in data["sections"][0]

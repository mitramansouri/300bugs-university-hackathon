"""US1: AI second opinion on fake run B with FakeAI (no network)."""

import json

import pytest

from pipe_analysis import config, fake
from pipe_analysis.ai import opinion, select
from pipe_analysis.ai.client import AIUnavailable, FakeAI
from pipe_analysis.cli import run_analyze
from pipe_analysis.models import Status


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ai")
    data = fake.generate(tmp / "fake", 42)
    _, out_a = run_analyze(data / "run_A/coco.json", data / "run_A/images", data / "run_A/run.json",
                           out=tmp / "out/run_A")
    b = dict(coco=data / "run_B/coco.json", images=data / "run_B/images", run=data / "run_B/run.json",
             previous=out_a / "defects.json")
    return tmp, b


def analyze_b(runs, name, client=None, **kw):
    tmp, b = runs
    res, out = run_analyze(**b, out=tmp / "out" / name, ai=client is not None, ai_client=client, **kw)
    return res, out, json.loads((out / "defects.json").read_text(encoding="utf-8"))


def test_selection_and_rules_unchanged(runs):
    res0, _, plain = analyze_b(runs, "plain")
    cfg = config.load_config()
    expected = {d.defect_id for d in res0.defects
                if d.status == Status.ESCALATE or select.borderline(d, cfg) is not None}
    assert expected, "fake run B should have borderline defects"
    res, _, data = analyze_b(runs, "ai", FakeAI())
    done = {d["defect_id"] for d in data["defects"] if d["ai_opinion"]["status"] == "done"}
    assert done == expected
    for p, q in zip(plain["defects"], data["defects"]):
        assert (p["status"], p["reason"]) == (q["status"], q["reason"])
        assert p["ai_opinion"]["status"] == "not_requested"
        assert q["ai_opinion"]["label"] == opinion.LABEL
    assert plain["pipe"]["status"] == data["pipe"]["status"]
    assert data["schema_version"] == "1.1"
    assert data["pipe"]["ai_summary"]["counts"]["agree"] == len(expected)


def test_malformed_and_unavailable(runs):
    ai = FakeAI({("opinion", "D-003"): {"verdict": "maybe", "findings": []},
                 ("opinion", "D-004"): AIUnavailable("no connection to the AI service")})
    _, _, data = analyze_b(runs, "bad", ai)
    ops = {d["defect_id"]: d["ai_opinion"] for d in data["defects"]}
    assert ops["D-003"]["status"] == "unavailable" and ops["D-003"]["status_note"] == "invalid response"
    assert ops["D-004"]["status"] == "unavailable" and "connection" in ops["D-004"]["status_note"]


def test_disagree_needs_reason_and_unknown_class_kept():
    raw = {"verdict": "disagree", "suggested_status": "monitor", "seen_class": "spider web",
           "findings": ["a line"], "disagreement_reason": "", "human_checks": ["look"]}
    assert opinion.normalise(raw, "m", "escalate", "k")["status"] == "unavailable"
    raw["disagreement_reason"] = "thin line only"
    op = opinion.normalise(raw, "m", "escalate", "k")
    assert op["status"] == "done" and op["seen_class"] == "other"
    assert op["raw_unparsed"] == {"seen_class": "spider web"}
    assert not any("confidence" in k or "prob" in k for k in op)


def test_cache_rerun_byte_identical(runs):
    first = FakeAI()
    _, out, d1 = analyze_b(runs, "cache", first)
    assert first.calls
    second = FakeAI()
    _, _, d2 = analyze_b(runs, "cache", second)
    assert second.calls == []  # every answer came from the cache
    assert all(d["ai_opinion"]["origin"] == "cached" for d in d2["defects"] if d["ai_opinion"]["status"] == "done")
    bytes2 = (out / "defects.json").read_bytes()
    analyze_b(runs, "cache", FakeAI())
    assert (out / "defects.json").read_bytes() == bytes2

"""Scenario A end-to-end: run B (2026) vs run A (2025) reproduces the planted results."""

import json

import pytest

from pipe_analysis import fake
from pipe_analysis.cli import run_analyze


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("demo")
    data = fake.generate(tmp / "fake", 42)
    _, out_a = run_analyze(data / "run_A/coco.json", data / "run_A/images", data / "run_A/run.json",
                           out=tmp / "out/run_A")
    _, out_b = run_analyze(data / "run_B/coco.json", data / "run_B/images", data / "run_B/run.json",
                           previous=out_a / "defects.json", out=tmp / "out/run_B")
    return out_b, json.loads((out_b / "defects.json").read_text(encoding="utf-8"))


def at(result, metres):
    found = [d for d in result["defects"] if abs(d["distance_m"] - metres) <= 0.5]
    assert len(found) == 1, f"expected one defect near {metres} m, got {len(found)}"
    return found[0]


def test_planted_defects(scenario):
    _, r = scenario
    assert len(r["defects"]) == 4
    assert at(r, 3)["status"] == "ok"
    d7 = at(r, 7)
    assert d7["change"]["label"] == "grown" and d7["status"] == "urgent"
    assert at(r, 10)["change"]["label"] == "new"
    assert at(r, 12)["change"]["label"] == "unchanged"
    assert [p["label"] for p in r["previous_only"]] == ["not_found"]
    assert r["previous_only"][0]["distance_m"] == pytest.approx(16, abs=0.5)
    assert r["pipe"]["status"] == "urgent"


def test_unverified_stretch_and_outputs(scenario):
    out_b, r = scenario
    (s,) = r["pipe"]["unverified_stretches"]
    assert s["cause"] == "too_dark"
    assert s["from_m"] == pytest.approx(17, abs=0.5) and s["to_m"] == pytest.approx(19, abs=0.5)
    assert (out_b / "unrolled.png").is_file()
    assert all((out_b / d["annotated_image"]).is_file() for d in r["defects"])
    assert all(d["reason"] for d in r["defects"])

"""US2: what-if re-rating on fake run B (FR-016)."""

import json

import pytest

from pipe_analysis import fake
from pipe_analysis.ai import whatif
from pipe_analysis.cli import run_analyze
from pipe_analysis.config import DEFAULT_CONFIG


@pytest.fixture(scope="module")
def run_b(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("whatif")
    data = fake.generate(tmp / "fake", 42)
    _, out_a = run_analyze(data / "run_A/coco.json", data / "run_A/images", data / "run_A/run.json",
                           out=tmp / "out/run_A")
    _, out_b = run_analyze(data / "run_B/coco.json", data / "run_B/images", data / "run_B/run.json",
                           previous=out_a / "defects.json", out=tmp / "out/run_B")
    return out_b / "defects.json"


def test_baseline_reproduces_stored_statuses(run_b):
    data = json.loads(run_b.read_text(encoding="utf-8"))
    defects, summ = whatif.rate_all(data, data["config_used"])
    assert [(d.defect_id, d.status.value, d.reason) for d in defects] == \
        [(x["defect_id"], x["status"], x["reason"]) for x in data["defects"]]
    assert summ.status.value == data["pipe"]["status"]


def test_span_repair_130(run_b):
    before, cfg_before = run_b.read_bytes(), DEFAULT_CONFIG.read_bytes()
    data = json.loads(before)
    res = whatif.what_if(data, {"rules.span_repair_deg": 130})
    assert [(c["defect_id"], c["old_status"], c["new_status"]) for c in res["changed"]] == \
        [("D-002", "urgent", "plan_repair")]
    assert res["pipe_status"] == {"old": "urgent", "new": "plan_repair"}
    assert res["unchanged_count"] == 3
    assert run_b.read_bytes() == before and DEFAULT_CONFIG.read_bytes() == cfg_before
    assert data == json.loads(before)  # the input dict is not mutated either


@pytest.mark.parametrize("overrides", [{"rules.nope": 1}, {"coverage.min_gap_m": 1},
                                       {"rules.use_width_rules": 0}, {"rules.span_repair_deg": "130"}, {}])
def test_bad_overrides_rejected(run_b, overrides):
    with pytest.raises(whatif.WhatIfError):
        whatif.what_if(json.loads(run_b.read_text(encoding="utf-8")), overrides)

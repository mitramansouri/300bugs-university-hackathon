import copy

from pipe_analysis.config import load_config
from pipe_analysis.models import Change, Defect, Geometry, Status, ViewType
from pipe_analysis.rules import rate

CFG = load_config()


def defect(view=ViewType.TUNNEL, **g):
    geo = Geometry(**{"clock": 3.0, "clock_from": 1.5, "clock_to": 4.5, "span_deg": 15.0,
                      "orientation": "circumferential", "width_rel": 0.004, "arms": 2, **g})
    return Defect("D-001", "crack", "f.png", view, geo, ["f.png#1"])


def test_100_degree_arc_is_plan_repair():
    d = defect(span_deg=100.0)
    rate(d, CFG)
    assert d.status == Status.PLAN_REPAIR
    assert d.reason.startswith("PLAN_REPAIR: circumferential crack spanning 100°")


def test_hairline_is_ok_with_reason():
    d = defect()
    rate(d, CFG)
    assert d.status == Status.OK
    assert "acceptable" in d.reason and d.fired_rules == []


def test_unknown_view_escalates():
    d = defect(view=ViewType.UNKNOWN, clock=None, span_deg=None)
    rate(d, CFG)
    assert d.status == Status.ESCALATE


def test_growth_bump_raises_one_level():
    d = defect(span_deg=125.0)
    d.change = Change("grown", "grown 25% since 2025 (span 100° → 125°)", "D-002", "span_deg", 100.0, 125.0, 25.0)
    rate(d, CFG)
    assert d.status == Status.URGENT
    assert "raised one level" in d.reason


def test_width_rules_can_be_disabled():
    cfg = copy.deepcopy(CFG)
    cfg["rules"]["use_width_rules"] = False
    d = defect(width_rel=0.3)
    rate(d, cfg)
    assert d.status == Status.OK and "width not assessed" in d.reason


def test_class_names_from_config():
    d = defect()
    d.class_name = "Crack"  # case-insensitive
    rate(d, CFG)
    assert d.status == Status.OK
    d.class_name = "Obstruction"
    rate(d, CFG)
    assert d.status == Status.ESCALATE and "not a crack" in d.reason


def test_branching_rules_can_be_disabled():
    cfg = copy.deepcopy(CFG)
    cfg["rules"]["use_branching_rules"] = False
    d = defect(arms=4)
    rate(d, cfg)
    assert d.status == Status.OK and "branching not assessed" in d.reason

import json
from pathlib import Path

import pytest

from app.pipeline.geometry import point_at_distance, route_length

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared" / "geometry_cases.json").read_text())
ROUTE = [tuple(p) for p in CASES["route"]]


def test_route_length():
    assert route_length(ROUTE) == pytest.approx(CASES["length"])


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: f"d={c['d']}")
def test_point_at_distance(case):
    x, y = point_at_distance(ROUTE, case["d"])
    assert x == pytest.approx(case["point"][0])
    assert y == pytest.approx(case["point"][1])

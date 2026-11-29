import math

import cv2
import numpy as np
import pytest

from pipe_analysis.config import load_config
from pipe_analysis.geometry import arc_of_angles, measure, to_clock
from pipe_analysis.models import ViewType

CFG = load_config()
C = (320.0, 240.0)


def draw_arc(from_deg, to_deg, r=150, thick=3):
    m = np.zeros((480, 640), np.uint8)
    pts = [(C[0] + r * math.sin(math.radians(a)), C[1] - r * math.cos(math.radians(a)))
           for a in np.linspace(from_deg, to_deg, 80)]
    cv2.polylines(m, [np.round(pts).astype(np.int32)], False, 1, thick)
    return m


def draw_radial(clock, r0=60, r1=200, thick=3):
    a = math.radians(clock * 30)
    p0 = (round(C[0] + r0 * math.sin(a)), round(C[1] - r0 * math.cos(a)))
    p1 = (round(C[0] + r1 * math.sin(a)), round(C[1] - r1 * math.cos(a)))
    m = np.zeros((480, 640), np.uint8)
    cv2.line(m, p0, p1, 1, thick)
    return m


def geo(mask):
    return measure(mask, ViewType.TUNNEL, C, (640, 480), 300, CFG)


def test_arc_two_to_four_oclock():
    g = geo(draw_arc(60, 120))
    assert g.clock == pytest.approx(3, abs=0.5)
    assert g.span_deg == pytest.approx(60, abs=15)
    assert g.orientation == "circumferential"


def test_wraparound_across_twelve():
    g = geo(draw_arc(-30, 30))  # 11 -> 1 o'clock
    assert g.clock == 12
    assert g.span_deg == pytest.approx(60, abs=15)


def test_radial_is_longitudinal():
    g = geo(draw_radial(8))
    assert g.orientation == "longitudinal"
    assert g.clock == pytest.approx(8, abs=0.5)


def test_arc_of_angles_largest_gap():
    start, end, span = arc_of_angles(np.array([350.0, 355.0, 0.0, 5.0, 10.0]))
    assert (start, end, span) == (350.0, 10.0, 20.0)
    assert to_clock(0) == 12 and to_clock(95) == 3


def test_y_crack_has_three_arms():
    m = np.zeros((300, 300), np.uint8)
    for p in [(150, 40), (60, 260), (240, 260)]:
        cv2.line(m, (150, 150), p, 1, 3)
    g = measure(m, ViewType.CLOSE_UP, None, (300, 300), None, CFG)
    assert g.arms == 3

"""Frame gate on a fixed scores fixture (constitution: required test, adapted in feature 009)."""
from app.pipeline.extract import crack_frames, frame_has_crack

DT = 0.2  # 5 samples per second


def rows(spec):
    """spec: list of (score, area) per sample, starting at t=0."""
    return [(round(i * DT, 3), s, a) for i, (s, a) in enumerate(spec)]


NONE = (0.1, 0.0)
HIT = (0.9, 0.005)
FAINT = (0.55, 0.003)
TINY = (0.9, 0.0005)
LOW = (0.45, 0.01)


def test_gate_on_fixture():
    assert crack_frames(rows([NONE, HIT, FAINT, TINY, LOW, HIT])) == [0.2, 0.4, 1.0]


def test_thresholds_are_inclusive():
    assert frame_has_crack(0.5, 0.002)
    assert not frame_has_crack(0.4999, 0.01)
    assert not frame_has_crack(0.9, 0.0019)


def test_overrides():
    assert frame_has_crack(0.3, 0.001, score_threshold=0.2, area_threshold=0.001)

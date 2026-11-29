"""Model slot: output validation and the stand-in detector (specs/001-model-slot)."""
import numpy as np
import pytest

from app.pipeline.run_model import check_prediction
from app.pipeline.synthetic import render_frame, sample_frame
from model_slot.mock_model import MockCrackModel


def test_clips_and_replaces_non_finite():
    mask = np.array([[np.nan, np.inf], [-1.0, 2.0]], dtype=np.float32)
    out, score = check_prediction(mask, float("nan"), (2, 2))
    assert out.tolist() == [[0.0, 0.0], [0.0, 1.0]]
    assert score == 0.0
    assert check_prediction(np.zeros((2, 2)), 7, (2, 2))[1] == 1.0


def test_wrong_shape_is_a_plain_error():
    with pytest.raises(ValueError, match="expected \\(4, 4\\)"):
        check_prediction(np.zeros((2, 2)), 0.5, (4, 4))


def test_mock_is_deterministic_and_finds_the_sample_crack():
    m = MockCrackModel()
    frame = sample_frame()
    a, sa = m.predict(frame)
    b, sb = m.predict(frame)
    assert sa == sb and np.array_equal(a, b)
    assert sa > 0.5 and (a >= 0.5).mean() > 0.002


def test_mock_quiet_without_cracks():
    mask, score = MockCrackModel().predict(render_frame(0.5, 1, []))
    assert score < 0.5 and (mask >= 0.5).mean() < 0.002

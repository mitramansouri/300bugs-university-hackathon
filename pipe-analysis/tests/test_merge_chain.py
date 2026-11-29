"""[merge] chain_unplaced (PipeScout feature 009, research R5)."""

from __future__ import annotations

import copy

from pipe_analysis import config, merge
from pipe_analysis.models import Frame, FrameQuality, Geometry, Observation, ViewType


def _frame(i: int, d: float, placed: bool) -> Frame:
    f = Frame(frame_id=f"f{i}", image_path=None, width=100, height=100, distance_m=d)
    f.quality = FrameQuality.USABLE
    f.view = ViewType.TUNNEL if placed else ViewType.UNKNOWN
    return f


def _obs(f: Frame, clock: float | None, area: int = 50) -> Observation:
    g = Geometry(clock=clock, clock_from=None if clock is None else clock - 1,
                 clock_to=None if clock is None else clock + 1, span_deg=None if clock is None else 60.0)
    return Observation(obs_id=f"{f.frame_id}#1", frame_id=f.frame_id, annotation_id=1, class_name="crack",
                       model_score=0.8, area_px=area, bbox_px=[0, 0, 1, 1], geometry=g)


def _run(chain: bool, layout):
    cfg = copy.deepcopy(config.load_config())
    cfg["merge"]["chain_unplaced"] = chain
    frames, obs = {}, []
    for i, (d, clock) in enumerate(layout):
        f = _frame(i, d, clock is not None)
        frames[f.frame_id] = f
        obs.append(_obs(f, clock))
    return merge.merge_observations(obs, frames, cfg)


def test_key_is_in_the_shipped_config():
    assert config.load_config()["merge"]["chain_unplaced"] is True


def test_unplaced_frames_within_distance_become_one_defect():
    layout = [(0.6, None), (0.65, None), (0.7, None), (0.75, None)]
    assert len(_run(False, layout)) == 4
    defects = _run(True, layout)
    assert len(defects) == 1 and defects[0].observation_count == 4
    assert (defects[0].seen_from_m, defects[0].seen_to_m) == (0.6, 0.75)


def test_chain_continues_into_a_placed_frame_and_keeps_far_cracks_apart():
    layout = [(1.0, None), (1.1, None), (1.2, 12.0), (3.0, None)]  # 3.0 m is > merge_distance_m away
    defects = _run(True, layout)
    assert [d.observation_count for d in defects] == [3, 1]


def test_placed_observations_still_need_the_same_place():
    layout = [(1.0, 3.0), (1.05, 9.0)]  # opposite walls, both placed: two cracks, as before
    assert len(_run(True, layout)) == 2

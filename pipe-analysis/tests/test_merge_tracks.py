"""Merging by the segmenter's track id (video input, [merge] use_track_ids)."""

import copy

from pipe_analysis import config
from pipe_analysis.merge import merge_observations
from pipe_analysis.models import Frame, FrameQuality, Geometry, Observation, ViewType


def frame(i, view=ViewType.UNKNOWN):
    return Frame(frame_id=f"f{i}", image_path=None, width=100, height=100, distance_m=i * 0.1,
                 quality=FrameQuality.USABLE, view=view)


def obs(i, track, clock=None, area=10):
    g = Geometry(clock=clock, clock_from=clock, clock_to=clock, span_deg=10.0 if clock else None)
    return Observation(f"f{i}#{i}", f"f{i}", i, "crack", 0.7, area, [0, 0, 1, 1], g, track_id=track)


def test_track_without_centre_is_one_defect():
    cfg = config.load_config()
    frames = {f"f{i}": frame(i) for i in range(6)}
    o = [obs(i, 0, area=i) for i in range(4)] + [obs(4, 1), obs(5, 1)]
    defects = merge_observations(o, frames, cfg)
    assert sorted(d.observation_count for d in defects) == [2, 4]


def test_located_frame_wins_and_contradiction_splits():
    cfg = config.load_config()
    frames = {"f0": frame(0), "f1": frame(1, ViewType.TUNNEL), "f2": frame(2, ViewType.TUNNEL)}
    defects = merge_observations([obs(0, 7, area=99), obs(1, 7, clock=3.0), obs(2, 7, clock=9.0)], frames, cfg)
    assert len(defects) == 2  # 3 o'clock and 9 o'clock cannot be the same crack
    first = next(d for d in defects if d.observation_count == 2)
    assert first.best_frame == "f1"  # position known beats the bigger mask without a centre


def test_switch_off_restores_old_behaviour():
    cfg = copy.deepcopy(config.load_config())
    cfg["merge"]["use_track_ids"] = False
    frames = {f"f{i}": frame(i) for i in range(3)}
    assert len(merge_observations([obs(i, 0) for i in range(3)], frames, cfg)) == 3

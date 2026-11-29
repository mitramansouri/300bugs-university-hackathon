"""The engine adapter (specs/009-pipe-analysis-engine/contracts/engine-adapter.md)."""
import json

import cv2
import numpy as np
import pytest

from app.pipeline import analysis
from app.pipeline.analysis import AnalysisError, AnalysisRecorder, EngineResult, crack_components, map_engine_output, rate, rle_encode
from app.pipeline.assemble import build_inspection, section_verdict

STATUSES = ["ok", "monitor", "plan_repair", "urgent", "escalate"]


def test_rle_round_trip_through_engine_decoder():
    rng = np.random.default_rng(1)
    m = (rng.random((37, 53)) > 0.7).astype(np.uint8)
    m[0, 0] = 1  # starts with foreground: first background run is 0
    back = analysis.decode_for_test(rle_encode(m), 37, 53)
    assert np.array_equal(back, m)


def test_components_keep_one_crack_together_and_split_far_ones():
    m = np.zeros((200, 200), np.uint8)
    cv2.line(m, (10, 20), (60, 20), 1, 2)
    cv2.line(m, (62, 20), (110, 20), 1, 2)  # 2 px gap: same crack
    cv2.line(m, (20, 150), (150, 150), 1, 2)  # far away: second crack
    assert len(crack_components(m)) == 2
    assert crack_components(np.zeros((50, 50), np.uint8)) == []


def test_recorder_gate_and_files(tmp_path):
    rec = AnalysisRecorder(tmp_path)
    frame = np.full((720, 1280, 3), 128, np.uint8)
    mask = np.zeros((360, 640), np.float32)
    mask[100:110, 50:400] = 1.0
    rec.add(0.0, frame, mask, 0.9)          # passes the gate
    rec.add(0.4, frame, mask, 0.3)          # score too low
    rec.add(0.8, frame, None, 0.9)          # no mask
    rec.add(1.2, frame, mask * 0, 0.9)      # empty mask
    out = rec.finish("t1", "2026-11-28T00:00:00Z", speed_mps=0.5, route_length_m=0.5)
    coco = json.loads((out / "coco.json").read_text(encoding="utf-8"))
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert [a["image_id"] for a in coco["annotations"]] == [1]
    assert coco["images"][0]["width"] == 640 and coco["images"][0]["height"] == 360
    assert [f["distance_m"] for f in run["frames"]] == [0.0, 0.2, 0.4, 0.5]  # clamped to the route end
    assert {f["distance_source"] for f in run["frames"]} == {"speed_time"}
    assert len(list((out / "images").glob("*.jpg"))) == 4
    assert coco["categories"] == [{"id": 1, "name": "crack"}]  # untracked: unchanged (feature 012 FR-006)
    assert not (out / "tracks.json").exists()


# ---- feature 012: model object tracks ---------------------------------------------------------------

def _line_mask(row: int, shape=(360, 640)) -> np.ndarray:
    m = np.zeros(shape, np.float32)
    m[row:row + 6, 100:500] = 1.0
    return m


def test_tracked_objects_get_own_categories_and_tracks(tmp_path):
    rec = AnalysisRecorder(tmp_path)
    frame = np.full((720, 1280, 3), 128, np.uint8)
    a, b = _line_mask(100), _line_mask(250)
    rec.add(1.0, frame, np.maximum(a, b), 0.9, objects=[(3, a, 0.8, 0.9), (7, b, 0.7, 1.4)])
    rec.add(1.2, frame, a, 0.9, objects=[(3, a, 0.8, 0.9)])
    out = rec.finish("t", "2026-11-29T00:00:00Z", speed_mps=0.1, route_length_m=5.0)
    coco = json.loads((out / "coco.json").read_text(encoding="utf-8"))
    tracks = json.loads((out / "tracks.json").read_text(encoding="utf-8"))
    names = {c["id"]: c["name"] for c in coco["categories"]}
    assert names == {1: "crack", 2: "crack-object-3", 3: "crack-object-7"}
    assert [(x["image_id"], names[x["category_id"]], x["score"]) for x in coco["annotations"]] == [
        (1, "crack-object-3", 0.8), (1, "crack-object-7", 0.7), (2, "crack-object-3", 0.8)]
    # run start is never after the frame it belongs to
    assert tracks == {"1": {"objectId": 3, "runStartSec": 0.9}, "2": {"objectId": 7, "runStartSec": 1.0},
                      "3": {"objectId": 3, "runStartSec": 0.9}}


def test_one_object_in_two_pieces_stays_one_annotation(tmp_path):
    rec = AnalysisRecorder(tmp_path)
    frame = np.full((720, 1280, 3), 128, np.uint8)
    two = np.maximum(_line_mask(60), _line_mask(300))  # far apart: crack_components would split it
    assert len(crack_components(two >= 0.5)) == 2
    rec.add(0.0, frame, two, 0.9, objects=[(0, two, 0.9, 0.0)])
    out = rec.finish("t", "2026-11-29T00:00:00Z", speed_mps=0.1, route_length_m=5.0)
    assert len(json.loads((out / "coco.json").read_text(encoding="utf-8"))["annotations"]) == 1


def _rate_two_objects(tmp_path, tracked: bool):
    """Six frames 0.2 s apart at 0.1 m/s: object 1 on frames 0-2, object 2 on frames 3-5, same place.
    The plain grey frames have no visible pipe centre, so the engine chains them (the real case)."""
    rec = AnalysisRecorder(tmp_path)
    frame = np.full((720, 1280, 3), 128, np.uint8)
    for k in range(6):
        obj = 1 if k < 3 else 2
        m = _line_mask(150)
        rec.add(k * 0.2, frame, m, 0.9, objects=[(obj, m, 0.9, 0.0 if obj == 1 else 0.6)] if tracked else None)
    out = rec.finish("t", "2026-11-29T00:00:00Z", speed_mps=0.1, route_length_m=5.0)
    return out, rate(out, coarse_masks=False)


def test_engine_never_joins_two_objects_and_rates_them_as_cracks(tmp_path):
    _, plain = _rate_two_objects(tmp_path / "plain", tracked=False)
    assert len(plain.defects) == 1  # without tracks the engine glues both objects together
    out, res = _rate_two_objects(tmp_path / "tracked", tracked=True)
    assert len(res.defects) == 2
    data = json.loads((out / "defects.json").read_text(encoding="utf-8"))
    rules = {r["rule_id"] for d in data["defects"] for r in d["fired_rules"]}
    assert "escalate_unknown_class" not in rules  # per-object kinds are rated as cracks (FR-002)
    names = data["config_used"]["classes"]["crack_names"]
    assert {"crack-object-1", "crack-object-2"} <= set(names)  # stored with the inspection (constitution VIII)
    assert not any("crack-object" in (d["reason"] + json.dumps(d["firedRules"])) for d in res.defects)


def _engine_data():
    defects = []
    for i, st in enumerate(STATUSES):
        placed = st != "escalate"
        defects.append({
            "defect_id": f"D-{i + 1:03d}", "status": st, "reason": f"{st.upper()}: because",
            "fired_rules": [{"rule_id": "span_repair", "level": st, "value": 1, "threshold": 1, "text": "t"}],
            "best_frame": f"f{2 * i + 1:05d}.jpg",
            "observation_ids": [f"f{2 * i:05d}.jpg#1", f"f{2 * i + 1:05d}.jpg#2"],
            "geometry": {"clock": 3.0 if placed else None, "clock_from": 2.0 if placed else None,
                         "clock_to": 4.0 if placed else None, "span_deg": 60.04 if placed else None,
                         "orientation": "circumferential" if placed else None, "clock_note": None},
            "annotated_image": f"annotated/f{2 * i + 1:05d}.png",
        })
    return {
        "generated_by": "pipe_analysis 0.1.0",
        "pipe": {"status": "urgent", "reason": "URGENT: D-004", "verified_length_m": 4.0, "unverified_length_m": 1.0,
                 "unverified_share": 0.2, "unverified_stretches": [
                     {"from_m": 2.0, "to_m": 3.0, "length_m": 1.0, "cause": "too_dark", "frame_count": 3}]},
        "defects": defects,
        "frames": [{"frame_id": "f00009.jpg", "center_note": "pipe center not found: no dark blob"}],
        "limitations": ["All thresholds are the team's own assumptions", "Model trained on ~20 labelled images; x"],
        "warnings": ["w1"],
    }


RUN_FRAMES = [{"file_name": f"f{i:05d}.jpg", "timestamp_s": i * 0.4, "score": 0.5 + 0.04 * i} for i in range(10)]


def test_mapping_one_case_per_status():
    res = map_engine_output(_engine_data(), RUN_FRAMES)
    assert [d["status"] for d in res.defects] == STATUSES
    first = res.defects[0]
    assert (first["timeSec"], first["startSec"], first["endSec"]) == (0.4, 0.0, 0.8)
    assert first["confidence"] == 0.52  # mean of 0.50 and 0.54
    assert (first["clock"], first["clockFrom"], first["clockTo"], first["spanDeg"]) == (3.0, 2.0, 4.0, 60.0)
    assert first["firedRules"] == [{"ruleId": "span_repair", "level": "ok", "text": "t"}]
    esc = res.defects[-1]
    assert esc["clock"] is None and esc["clockFrom"] is None and esc["orientation"] is None
    assert esc["positionNote"] == "pipe center not found: no dark blob"


def test_mapping_uses_the_tracked_run_start():
    # Defect i has observations at 0.8 i and 0.8 i + 0.4 s (annotation ids #1 and #2).
    plain = [d["startSec"] for d in map_engine_output(_engine_data(), RUN_FRAMES).defects]
    assert plain == [0.0, 0.8, 1.6, 2.4, 3.2]
    run = {"objectId": 4, "runStartSec": 1.37}
    tracked = [d["startSec"] for d in map_engine_output(_engine_data(), RUN_FRAMES, {"1": run, "2": run}).defects]
    assert tracked == [0.0, 0.8, 1.37, 1.37, 1.37]  # never later than the crack's own first sample
    partly = map_engine_output(_engine_data(), RUN_FRAMES, {"1": run}).defects  # one untracked observation
    assert [d["startSec"] for d in partly] == plain
    assert [d["timeSec"] for d in map_engine_output(_engine_data(), RUN_FRAMES, {"1": run, "2": run}).defects] == [
        d["timeSec"] for d in map_engine_output(_engine_data(), RUN_FRAMES).defects]


def test_mapping_pipe_and_limitations():
    res = map_engine_output(_engine_data(), RUN_FRAMES)
    assert res.pipe["status"] == "urgent" and res.pipe["unverifiedShare"] == 0.2
    assert res.pipe["unverifiedStretches"] == [
        {"fromM": 2.0, "toM": 3.0, "lengthM": 1.0, "cause": "too_dark", "causeText": "too dark"}]
    assert not any(s.startswith("Model trained") for s in res.pipe["limitations"])
    assert any("assumptions" in s for s in res.pipe["limitations"])
    assert res.warnings == ["w1"]


def _crack(cid, status):
    return {"id": cid, "status": status}


def test_section_worst_status():
    assert section_verdict([]) == ("ok", "No cracks found.")
    assert section_verdict([_crack("C1", "monitor"), _crack("C2", "urgent"), _crack("C3", "plan_repair")]) == (
        "urgent", "3 cracks; worst: Urgent repair (C2).")
    assert section_verdict([_crack("C1", "escalate"), _crack("C2", "escalate")]) == (
        "escalate", "2 cracks need expert review.")
    assert section_verdict([_crack("C1", "ok"), _crack("C2", "escalate")]) == (
        "ok", "2 cracks; worst: OK, no action (C1). 1 needs expert review.")


def test_needs_review_from_escalate_or_low_confidence(tmp_path):
    res = map_engine_output(_engine_data(), RUN_FRAMES)
    data = build_inspection(insp_id="t", folder=tmp_path, created_at="2026-11-28T00:00:00Z", fps=10,
                            duration_sec=4, speed_mps=1.0, route=[(0, 0), (4, 0)], engine=res,
                            source="processed", model_name="mock")
    review = {c["status"]: c["needsReview"] for c in data["cracks"]}
    assert review == {"ok": True, "monitor": False, "plan_repair": False, "urgent": False, "escalate": True}  # ok: 0.52 < 0.6
    assert data["inspection"]["schemaVersion"] == 2 and data["pipe"]["status"] == "urgent"
    assert data["inspection"]["warnings"] == ["Crack rating: w1"]


def test_engine_failure_becomes_analysis_error(tmp_path):
    with pytest.raises(AnalysisError, match="The crack rating step failed"):
        rate(tmp_path, coarse_masks=False)


def test_end_to_end_on_engine_fake_frames(tmp_path):
    """The engine's own synthetic tunnel frames, fed through the recorder like a video."""
    eng = analysis._engine()
    fake_dir = analysis.config.PIPE_ANALYSIS_DIR / "pipe_analysis"
    assert fake_dir.is_dir()
    from pipe_analysis import fake

    src = fake.generate(tmp_path / "fake", 42) / "run_A"
    coco = json.loads((src / "coco.json").read_text(encoding="utf-8"))
    run = {f["file_name"]: f for f in json.loads((src / "run.json").read_text(encoding="utf-8"))["frames"]}
    by_image = {}
    for a in coco["annotations"]:
        by_image.setdefault(a["image_id"], []).append(a)
    rec = AnalysisRecorder(tmp_path / "insp")
    for im in sorted(coco["images"], key=lambda im: run[im["file_name"]]["distance_m"]):
        img = cv2.imread(str(src / "images" / im["file_name"]))
        mask = np.zeros((im["height"], im["width"]), np.uint8)
        for a in by_image.get(im["id"], []):
            mask |= eng[2].decode(a["segmentation"], im["height"], im["width"])
        rec.add(run[im["file_name"]]["distance_m"] / 0.1, img, mask.astype(np.float32) if mask.any() else None, 0.9)
    out = rec.finish("fake", "2026-11-28T00:00:00Z", speed_mps=0.1, route_length_m=12.0)
    res = rate(out, coarse_masks=False)
    assert res.defects and all(d["reason"] for d in res.defects)
    assert any(d["clock"] is not None for d in res.defects)
    assert res.pipe["status"] in STATUSES
    assert (out / "defects.json").is_file() and any((out / "annotated").glob("*.png"))
    assert isinstance(res, EngineResult) and res.analysis_dir == out

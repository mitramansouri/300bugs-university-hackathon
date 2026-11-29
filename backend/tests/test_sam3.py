"""SAM 3.1 crack model (feature 010). The REAL vendored script runs unchanged in a child process against
an offline fake of the `openai` package (tests/fixtures/fake_openai, research R9): no network, no key."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from app import config, model_loader
from app.pipeline import synthetic
from app.pipeline.video_io import H264Writer
from model_slot import sam3_model
from model_slot.sam3_model import Sam3CrackModel, Sam3Error, VideoPrediction, load_annotations

FAKE_OPENAI = Path(__file__).parent / "fixtures" / "fake_openai"
VENDORED = Path(config.MODEL_SLOT_DIR) / "sam3"
SAM3_SCRIPT_SHA256 = "03513fe07ac6ebd9a9727c12d7e464aa88afc8a9b769a0db6876650d6f82049f"
KEY = "sk-test-SECRET-4f9a2"  # dummy key; must never show up anywhere


@pytest.fixture()
def fake_service(monkeypatch):
    """Route the child process to the fake openai package; returns a setter for FAKE_SAM3_* switches."""
    monkeypatch.setenv("PYTHONPATH", str(FAKE_OPENAI) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    monkeypatch.setenv("FAKE_SAM3_MODE", "ok")
    monkeypatch.delenv("FAKE_SAM3_NO_SCORE", raising=False)
    monkeypatch.delenv("FAKE_SAM3_FRAMES", raising=False)

    def setter(**env):
        for k, v in env.items():
            monkeypatch.setenv(f"FAKE_SAM3_{k.upper()}", str(v))

    return setter


def make_model(timeout_sec: float = 120) -> Sam3CrackModel:
    return Sam3CrackModel(script=config.SAM3_SCRIPT, api_key=KEY, prompt="crack", timeout_sec=timeout_sec)


def write_video(path: Path, frames: int = 30, fps: int = 10, size: tuple[int, int] | None = None) -> Path:
    w, h = size or (synthetic.W, synthetic.H)
    wr = H264Writer(path, w, h, fps)
    for i in range(frames):
        frame = synthetic.render_frame(2.0 + 0.02 * i, i)
        wr.write(cv2.resize(frame, (w, h)) if (w, h) != (synthetic.W, synthetic.H) else frame)
    wr.close()
    return path


def annotations(tmp_path: Path, frames: list[dict], width: int = 100, height: int = 60) -> Path:
    p = tmp_path / "annotations.json"
    p.write_text(json.dumps({"width": width, "height": height, "frames": frames}), encoding="utf-8")
    return p


def rect(x1, y1, x2, y2):
    return [[x1, y1], [x1, y2], [x2, y2], [x2, y1]]


# ---- T006: outlines -> masks and scores -------------------------------------------------------------

def test_outline_becomes_mask_with_the_scripts_area(tmp_path):
    # A 20 x 4 px outline as findContours reports it: area_pixels = 80 (research R2).
    p = annotations(tmp_path, [{"frame_index": 3, "objects": [{"score": 0.8, "segmentation": [rect(10, 20, 29, 23)],
                                                              "area_pixels": 80}]}])
    pred = load_annotations(p)
    mask, score = pred.at(3, (60, 100))
    assert score == pytest.approx(0.8)
    assert mask.dtype == np.float32 and mask.shape == (60, 100)
    assert abs(mask.sum() - 80) <= 0.01 * 60 * 100  # SC-002: within 1 % of the frame
    half, _ = pred.at(3, (30, 50))  # model-size frame
    assert abs(half.mean() - mask.mean()) <= 0.01


def test_several_outlines_merge_and_take_the_highest_score(tmp_path):
    p = annotations(tmp_path, [{"frame_index": 0, "objects": [
        {"score": 0.4, "segmentation": [rect(0, 0, 9, 9)]},
        {"score": 0.9, "segmentation": [rect(50, 30, 59, 39)]},
    ]}])
    mask, score = load_annotations(p).at(0, (60, 100))
    assert score == pytest.approx(0.9)
    assert mask[5, 5] == 1 and mask[35, 55] == 1 and mask.sum() == 200


def test_outline_without_score_counts_as_needs_review(tmp_path):
    p = annotations(tmp_path, [{"frame_index": 1, "objects": [{"score": None, "segmentation": [rect(0, 0, 4, 4)]}]}])
    _, score = load_annotations(p).at(1, (60, 100))
    assert score == sam3_model.NO_SCORE == 0.5 < config.REVIEW_THRESHOLD


def test_frame_without_outline_is_no_crack(tmp_path):
    p = annotations(tmp_path, [{"frame_index": 1, "objects": []}])
    mask, score = load_annotations(p).at(7, (60, 100))
    assert score == 0.0 and not mask.any()


def test_odd_sized_video_is_cropped_like_make_even(tmp_path):
    # 101 x 61 video: PipeScout drops the last column and row; the outline must stay put.
    p = annotations(tmp_path, [{"frame_index": 0, "objects": [{"score": 0.7, "segmentation": [rect(90, 50, 100, 60)]}]}],
                    width=101, height=61)
    mask, _ = load_annotations(p).at(0, (60, 100))
    assert mask.shape == (60, 100) and mask[55, 95] == 1 and mask[:50].sum() == 0


@pytest.mark.parametrize("content", ["not json", json.dumps({"frames": []}), json.dumps({"width": 1, "height": 1})])
def test_unreadable_annotations(tmp_path, content):
    p = tmp_path / "annotations.json"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(Sam3Error, match="could not be read"):
        load_annotations(p)
    with pytest.raises(Sam3Error, match="could not be read"):
        load_annotations(tmp_path / "missing.json")


# ---- feature 012: object tracks -----------------------------------------------------------------------

def tracked(tmp_path: Path, runs: dict[int, list[int]], fps: float = 30.0) -> Path:
    """annotations.json with one outline per object on the given frames; object k sits at row 10 + 10 * k."""
    frames: dict[int, list] = {}
    for obj, idx in runs.items():
        for i in idx:
            frames.setdefault(i, []).append({"object_id": obj, "score": 0.6 + obj / 100,
                                             "segmentation": [rect(10, 10 + 10 * obj, 29, 13 + 10 * obj)]})
    p = tmp_path / "annotations.json"
    p.write_text(json.dumps({"width": 100, "height": 60, "fps": fps,
                             "frames": [{"frame_index": i, "objects": o} for i, o in sorted(frames.items())]}),
                 encoding="utf-8")
    return p


def test_object_ids_are_kept_per_outline(tmp_path):
    pred = load_annotations(tracked(tmp_path, {0: [3, 4], 2: [4]}))
    assert pred.has_tracks and pred.fps == 30.0
    objs = pred.objects_at(4, (60, 100))
    assert [o for o, _, _ in objs] == [0, 2]
    (_, m0, s0), (_, m2, s2) = objs
    assert m0[10, 15] == 1 and m0[30, 15] == 0 and m2[30, 15] == 1 and m2[10, 15] == 0
    assert s0 == pytest.approx(0.6) and s2 == pytest.approx(0.62)
    union, score = pred.at(4, (60, 100))  # unchanged: all objects, highest score
    assert union.sum() == m0.sum() + m2.sum() and score == pytest.approx(0.62)
    assert pred.objects_at(7, (60, 100)) == []


def test_no_object_ids_means_no_tracks(tmp_path):
    p = annotations(tmp_path, [{"frame_index": 0, "objects": [{"score": 0.7, "segmentation": [rect(0, 0, 9, 9)]}]}])
    pred = load_annotations(p)
    assert not pred.has_tracks and pred.objects_at(0, (60, 100)) == []


def test_run_start_is_the_first_frame_of_the_run(tmp_path):
    # Object 1: frames 10-14, a 3-frame hole (15-17), 18-20, then a long gap, then 60-62.
    pred = load_annotations(tracked(tmp_path, {1: [10, 11, 12, 13, 14, 18, 19, 20, 60, 61, 62]}))
    assert pred.run_start_sec(1, 10, 6) == pytest.approx(10 / 30)
    assert pred.run_start_sec(1, 13, 6) == pytest.approx(10 / 30)
    assert pred.run_start_sec(1, 19, 6) == pytest.approx(10 / 30)  # short hole: same run
    assert pred.run_start_sec(1, 19, 1) == pytest.approx(18 / 30)  # strict: the hole splits it
    assert pred.run_start_sec(1, 61, 6) == pytest.approx(60 / 30)  # long gap: new run
    assert pred.run_start_sec(1, 40, 6) == pytest.approx(10 / 30)  # between runs: the run ending before
    assert pred.run_start_sec(1, 5, 6) == pytest.approx(5 / 30)    # before the object: never later than asked


def test_vendored_script_is_unchanged():
    # Byte-identical to the owner's file (mitramansouri/300bugs-university-hackathon, branch main,
    # sewer-crack/scripts/sam3_api.py, commit 065e071). When re-vendoring, update this hash.
    assert hashlib.sha256((VENDORED / "sam3_api.py").read_bytes()).hexdigest() == SAM3_SCRIPT_SHA256


# ---- shared: the app with SAM 3.1 selected ---------------------------------------------------------

ROUTE = b"x,y\n0,0\n1,0\n"


@pytest.fixture()
def sam3_app(tmp_path, monkeypatch, fake_service):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "inspections")
    monkeypatch.setattr(config, "PIPESCOUT_MODEL", "sam3")
    monkeypatch.setattr(config, "META_API_KEY", KEY)
    model_loader.reset()
    from app.main import app

    with TestClient(app) as c:
        yield c
    model_loader.reset()


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    return write_video(tmp_path_factory.mktemp("sam3vid") / "clip.mp4", frames=30, fps=10)


def upload(client, video: Path) -> str:
    with video.open("rb") as v:
        r = client.post("/api/inspections", files={"video": ("clip.mp4", v, "video/mp4"),
                                                    "route": ("route.csv", ROUTE, "text/csv")},
                        data={"speedMps": "0.2"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def wait(client, insp_id: str, timeout: float = 120) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/inspections/{insp_id}/status").json()
        if s["state"] in ("done", "error"):
            return s
        time.sleep(0.2)
    raise AssertionError("processing did not finish")


def frame_count(path: Path) -> int:
    cap = cv2.VideoCapture(str(path))
    n = 0
    while cap.read()[0]:
        n += 1
    cap.release()
    return n


def watch_sam3_launches(monkeypatch) -> list:
    """Records launches of the SAM 3.1 script; every other child process (e.g. ffmpeg) runs normally."""
    started: list = []
    real = sam3_model.subprocess.Popen

    def popen(cmd, *a, **k):
        if any("sam3_api.py" in str(part) for part in cmd):
            started.append(cmd)
            raise AssertionError("SAM 3.1 must not be started")
        return real(cmd, *a, **k)

    monkeypatch.setattr(sam3_model.subprocess, "Popen", popen)
    return started


def files_contain(folder: Path, needle: str) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_file() and needle.encode() in p.read_bytes()]


# ---- T010 (US1): an upload processed with SAM 3.1 --------------------------------------------------

def test_upload_with_sam3_gives_the_usual_inspection(sam3_app, clip):
    insp_id = upload(sam3_app, clip)
    status = wait(sam3_app, insp_id)
    assert status["state"] == "done", status
    data = sam3_app.get(f"/api/inspections/{insp_id}").json()
    insp = data["inspection"]
    assert insp["schemaVersion"] == 2 and insp["model"] == "SAM 3.1" and insp["source"] == "processed"
    assert data["cracks"], "the outlined frames 2-5 (0.2-0.5 s) must become a crack"
    for c in data["cracks"]:
        assert 0.1 <= c["timeSec"] <= 0.6 and c["confidence"] == pytest.approx(0.85, abs=0.01)

    folder = config.DATA_DIR / insp_id
    run = folder / "sam3"
    assert (run / "annotations.json").exists() and (run / "raw_api_output.txt").exists()
    assert (run / "sam3_log.txt").exists() and not (run / "overlay.mp4").exists()
    assert frame_count(folder / "processed.mp4") == frame_count(folder / "original.mp4") == 30

    # Processed video: highlighted exactly on the outlined frames (FR-005a), untouched elsewhere.
    a, b = cv2.VideoCapture(str(folder / "original.mp4")), cv2.VideoCapture(str(folder / "processed.mp4"))
    changed = []
    for _ in range(30):
        fa, fb = a.read()[1], b.read()[1]
        changed.append(float((cv2.absdiff(fa, fb).max(axis=2) > 60).mean()))
    a.release()
    b.release()
    assert all(changed[i] > 0.002 for i in range(2, 6)), changed
    assert all(changed[i] < 0.0005 for i in list(range(0, 2)) + list(range(7, 30))), changed
    assert not files_contain(folder, KEY)


# ---- feature 012: two tracked objects through the whole pipeline -------------------------------------

def crack_objects(folder: Path) -> dict[str, set[int]]:
    """defectId -> the SAM object ids of its observations (analysis/tracks.json + defects.json)."""
    tracks = json.loads((folder / "analysis" / "tracks.json").read_text(encoding="utf-8"))
    defects = json.loads((folder / "analysis" / "defects.json").read_text(encoding="utf-8"))["defects"]
    return {d["defect_id"]: {tracks[o.split("#", 1)[1]]["objectId"] for o in d["observation_ids"]} for d in defects}


def test_later_object_becomes_its_own_crack(sam3_app, clip, fake_service):
    # 10 fps clip, engine frames every 0.4 s (4 frames). Object 1 on frames 2-9, object 2 from frame 13.
    fake_service(objects="1:2-9,2:13-21")
    insp_id = upload(sam3_app, clip)
    assert wait(sam3_app, insp_id)["state"] == "done"
    folder = config.DATA_DIR / insp_id
    data = sam3_app.get(f"/api/inspections/{insp_id}").json()
    objects = crack_objects(folder)
    assert all(len(ids) == 1 for ids in objects.values()), objects  # SC-002: never two objects in one crack
    assert set().union(*objects.values()) == {1, 2}                  # SC-001: the later object is listed
    assert {c["defectId"] for c in data["cracks"]} == set(objects)
    assert "crack-object" not in (folder / "inspection.json").read_text(encoding="utf-8")  # FR-010
    # US2: first-seen = the first frame SAM outlined the object (frame 2 -> 0.2 s, frame 13 -> 1.3 s),
    # not the engine's samples (0.4 s, 1.6 s).
    first = {}
    for c in data["cracks"]:
        (obj,) = objects[c["defectId"]]
        first[obj] = min(first.get(obj, 99.0), c["startSec"])
    assert first == {1: pytest.approx(0.2), 2: pytest.approx(1.3)}


def test_empty_answer_gives_no_cracks(sam3_app, clip, fake_service):
    fake_service(mode="empty")
    insp_id = upload(sam3_app, clip)
    assert wait(sam3_app, insp_id)["state"] == "done"
    assert sam3_app.get(f"/api/inspections/{insp_id}").json()["cracks"] == []


def test_outlines_without_confidence_need_review(sam3_app, clip, fake_service):
    fake_service(no_score=1)
    insp_id = upload(sam3_app, clip)
    assert wait(sam3_app, insp_id)["state"] == "done"
    cracks = sam3_app.get(f"/api/inspections/{insp_id}").json()["cracks"]
    assert cracks and all(c["needsReview"] for c in cracks)


def test_stage_texts_reach_the_status(tmp_path, clip, fake_service):
    from app.pipeline.run_model import detect_video

    seen: list[tuple[float, str | None]] = []
    detect_video(clip, tmp_path, make_model(), lambda frac, text=None: seen.append((frac, text)))
    texts = [t for _, t in seen]
    for stage in (sam3_model.STAGE_SENDING, sam3_model.STAGE_FINDING, sam3_model.STAGE_READING, "preparing the videos"):
        assert stage in texts, texts
    fracs = [f for f, _ in seen]
    assert fracs == sorted(fracs) and fracs[-1] <= 1.0  # FR-009: never goes backwards


# ---- T015 (US2): detector panel and Test model -----------------------------------------------------

def test_no_key_means_not_loaded_with_the_fix(monkeypatch):
    monkeypatch.setattr(config, "PIPESCOUT_MODEL", "sam3")
    monkeypatch.setattr(config, "META_API_KEY", "")
    started = watch_sam3_launches(monkeypatch)
    model_loader.reset()
    try:
        s = model_loader.status()
        assert s == {"name": "SAM 3.1", "loaded": False, "msPerFrame": None, "cloud": True,
                     "error": sam3_model.MSG_NO_KEY}
        assert not started
    finally:
        model_loader.reset()


def test_missing_package_is_named(monkeypatch):
    real = sam3_model.importlib.util.find_spec
    monkeypatch.setattr(sam3_model.importlib.util, "find_spec",
                        lambda name: None if name == "meta_sam_parser" else real(name))
    with pytest.raises(Sam3Error, match=r"package meta-sam-parser\. Install them with: pip install -r requirements.txt"):
        make_model()


def test_missing_script_is_named(tmp_path):
    with pytest.raises(Sam3Error, match="script is missing"):
        Sam3CrackModel(script=tmp_path / "nope.py", api_key=KEY)


def test_panel_and_test_model_with_sam3(sam3_app):
    s = sam3_app.get("/api/model").json()
    assert s["name"] == "SAM 3.1" and s["loaded"] is True and s["cloud"] is True and s["error"] is None
    r = sam3_app.post("/api/model/test")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert float(r.headers["X-Score"]) == pytest.approx(0.85, abs=0.01)


def test_test_model_failure_is_plain(sam3_app, fake_service):
    fake_service(mode="connection")
    r = sam3_app.post("/api/model/test")
    assert r.status_code == 500 and r.json()["detail"] == sam3_model.MSG_CONNECTION


def test_predict_pads_odd_frames_back(fake_service):
    frame = cv2.resize(synthetic.sample_frame(), (321, 181))
    mask, score = make_model().predict(frame)
    assert mask.shape == (181, 321) and score == pytest.approx(0.85, abs=0.01) and mask.any()


# ---- T018 (US3): failures are plain and never show the key -----------------------------------------

@pytest.mark.parametrize("mode, message", [
    ("auth", sam3_model.MSG_AUTH),
    ("connection", sam3_model.MSG_CONNECTION),
    ("timeout", sam3_model.MSG_TIMEOUT),
    ("garbage", sam3_model.MSG_UNREADABLE),
    ("incomplete", sam3_model.MSG_UNFINISHED),
])
def test_failures_have_plain_messages(tmp_path, clip, fake_service, mode, message):
    fake_service(mode=mode)
    with pytest.raises(Sam3Error) as err:
        make_model().predict_video(clip, tmp_path / "sam3")
    assert str(err.value) == message
    assert (tmp_path / "sam3" / "sam3_log.txt").exists()


def test_wall_clock_limit_kills_the_run(tmp_path, clip, fake_service):
    fake_service(mode="slow")
    t0 = time.time()
    with pytest.raises(Sam3Error, match="took too long"):
        make_model(timeout_sec=3).predict_video(clip, tmp_path / "sam3")
    assert time.time() - t0 < 30


def test_key_never_leaks(sam3_app, clip, fake_service, caplog):
    fake_service(mode="leak")  # the fake prints the key and puts it in its exception
    caplog.set_level(logging.DEBUG)
    insp_id = upload(sam3_app, clip)
    status = wait(sam3_app, insp_id)
    assert status["state"] == "error"
    assert KEY not in status["error"] and status["error"].startswith("SAM 3.1 failed (OpenAIError).")
    folder = config.DATA_DIR / insp_id
    log_text = (folder / "sam3" / "sam3_log.txt").read_text(encoding="utf-8")
    assert "***" in log_text and KEY not in log_text
    assert not files_contain(folder, KEY)
    assert all(KEY not in rec.getMessage() for rec in caplog.records)


def test_failure_shows_within_seconds(sam3_app, clip, fake_service):
    fake_service(mode="auth")
    insp_id = upload(sam3_app, clip)
    t0 = time.time()
    status = wait(sam3_app, insp_id)
    assert status["state"] == "error" and status["error"] == sam3_model.MSG_AUTH
    assert time.time() - t0 < 10  # SC-003: 5 s after the failure, plus child start-up on a slow laptop


# ---- T019 (US4): nothing changes without opting in -------------------------------------------------

def test_default_is_the_mock_model_and_no_child_process(tmp_path, monkeypatch, clip):
    from app.pipeline.run_model import detect_video

    monkeypatch.setattr(config, "PIPESCOUT_MODEL", "mock")
    started = watch_sam3_launches(monkeypatch)
    model_loader.reset()
    try:
        s = model_loader.status()
        assert s["name"] == "mock" and s["loaded"] and s["cloud"] is False
        detect_video(clip, tmp_path, model_loader.get_model())
        assert not started and not (tmp_path / "sam3").exists()
    finally:
        model_loader.reset()

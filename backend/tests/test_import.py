"""Colab import (specs/004-colab-import): same result as path A, scores validation, warnings."""
import time

import pytest
from fastapi.testclient import TestClient

from app import config
from app.pipeline import synthetic
from app.pipeline.video_io import H264Writer

ROUTE = b"x,y\n0,0\n1,0\n1,0.5\n"  # 1.5 m = 0.25 m/s x 6 s


def clip(path, seconds, fps=15):
    w = H264Writer(path, synthetic.W, synthetic.H, fps)
    for i in range(int(seconds * fps)):
        w.write(synthetic.render_frame(2.0 + 0.25 * i / fps, i))
    w.close()
    return path


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "inspections")
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    d = tmp_path_factory.mktemp("import")
    return {"full": clip(d / "full.mp4", 6), "short": clip(d / "short.mp4", 3)}


def wait_done(client, insp_id):
    for _ in range(400):
        s = client.get(f"/api/inspections/{insp_id}/status").json()
        if s["state"] in ("done", "error"):
            return s
        time.sleep(0.3)
    raise AssertionError("did not finish")


def process_path_a(client, video):
    with video.open("rb") as v:
        r = client.post("/api/inspections", files={"video": ("v.mp4", v), "route": ("r.csv", ROUTE)}, data={"speedMps": "0.25"})
    insp_id = r.json()["id"]
    assert wait_done(client, insp_id)["state"] == "done"
    return insp_id, client.get(f"/api/inspections/{insp_id}").json()


def do_import(client, original, processed, scores: bytes):
    with original.open("rb") as o, processed.open("rb") as p:
        return client.post(
            "/api/inspections/import",
            files={"originalVideo": ("o.mp4", o), "processedVideo": ("p.mp4", p), "scores": ("s.csv", scores), "route": ("r.csv", ROUTE)},
            data={"speedMps": "0.25"},
        )


def test_import_matches_path_a(client, videos):
    a_id, a = process_path_a(client, videos["full"])
    folder = config.DATA_DIR / a_id
    r = do_import(client, folder / "original.mp4", folder / "processed.mp4", (folder / "scores.csv").read_bytes())
    assert r.status_code == 201, r.text
    b_id = r.json()["id"]
    assert wait_done(client, b_id)["state"] == "done"
    b = client.get(f"/api/inspections/{b_id}").json()

    # SC-002: same shape; the crack outlines are recovered from the overlay, so the engine sees
    # slightly different masks (coarse-mask mode) and exact numbers may differ.
    assert set(b) == set(a) and set(b["pipe"]) == set(a["pipe"])
    assert b["cracks"] and len(b["cracks"]) == len(a["cracks"])
    for ca, cb in zip(a["cracks"], b["cracks"]):
        assert set(ca) == set(cb)
        assert cb["startSec"] < ca["endSec"] and ca["startSec"] < cb["endSec"]  # same moment of the video
    assert b["inspection"]["source"] == "imported" and b["inspection"]["model"] == "imported"
    assert b["inspection"]["warnings"] == []
    assert any("disabled: masks are too coarse" in s for s in b["pipe"]["limitations"])
    for c in b["cracks"]:
        assert client.get(c["frameUrl"]).status_code == 200
        assert client.get(c["annotatedFrameUrl"]).status_code == 200


def test_identical_videos_give_no_outlines(client, videos):
    """Edge case: re-encoding noise is not an overlay; nothing is reported and the user is told."""
    scores = b"timeSec,score,area\n0,0.9,0.01\n0.2,0.9,0.01\n"
    r = do_import(client, videos["full"], videos["full"], scores)
    insp_id = r.json()["id"]
    assert wait_done(client, insp_id)["state"] == "done"
    data = client.get(f"/api/inspections/{insp_id}").json()
    assert data["cracks"] == []
    assert "No crack outline was found in the processed video." in data["inspection"]["warnings"]


@pytest.mark.parametrize(
    "scores, message",
    [
        (b"", "empty"),
        (b"timeSec,score\n0,0.5\n", "Scores line 1"),
        (b"timeSec,score,area\n0,0.5,0.1\n0.2,abc,0.1\n", "Scores line 3"),
        (b"timeSec,score,area\n0,0.5,0.1\n0.2,0.5,0.1\n0.4,1.5,0.1\n", "Scores line 4"),
        (b"timeSec,score,area\n3,0.5,0.1\n2,0.5,0.1\n", "go backwards"),
        (b"timeSec,score,area\n", "no rows"),
    ],
)
def test_bad_scores_refused(client, videos, scores, message):
    r = do_import(client, videos["full"], videos["full"], scores)
    assert r.status_code == 400 and message in r.json()["detail"]
    assert client.get("/api/inspections").json() == []


def test_length_mismatch_warning(client, videos):
    scores = b"timeSec,score,area\n0,0.1,0\n0.2,0.1,0\n"
    r = do_import(client, videos["full"], videos["short"], scores)
    insp_id = r.json()["id"]
    assert wait_done(client, insp_id)["state"] == "done"
    warnings = client.get(f"/api/inspections/{insp_id}").json()["inspection"]["warnings"]
    assert any("different lengths" in w for w in warnings)

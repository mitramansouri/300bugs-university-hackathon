"""API smoke test: upload with the mock model, poll to done, check the contract; invalid input."""
import time

import pytest
from fastapi.testclient import TestClient

from app import config
from app.pipeline import synthetic
from app.pipeline.video_io import H264Writer

ROUTE = b"x,y\n0,0\n1,0\n1,0.5\n"  # 1.5 m


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "inspections")
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def short_video(tmp_path_factory):
    path = tmp_path_factory.mktemp("vid") / "clip.mp4"
    w = H264Writer(path, synthetic.W, synthetic.H, 15)
    for i in range(90):  # 6 s at 0.25 m/s = 1.5 m, passing the first demo crack window
        w.write(synthetic.render_frame(2.0 + 0.25 * i / 15, i))
    w.close()
    return path


def wait_done(client, insp_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/inspections/{insp_id}/status").json()
        if s["state"] in ("done", "error"):
            return s
        time.sleep(0.3)
    raise AssertionError("processing did not finish")


def test_upload_process_and_read(client, short_video):
    with short_video.open("rb") as v:
        r = client.post(
            "/api/inspections",
            files={"video": ("clip.mp4", v, "video/mp4"), "route": ("route.csv", ROUTE, "text/csv")},
            data={"speedMps": "0.25"},
        )
    assert r.status_code == 201, r.text
    insp_id = r.json()["id"]
    status = wait_done(client, insp_id)
    assert status["state"] == "done", status

    data = client.get(f"/api/inspections/{insp_id}").json()
    insp = data["inspection"]
    for key in ("id", "createdAt", "originalVideoUrl", "processedVideoUrl", "durationSec", "fps", "speedMps",
                "route", "routeLengthM", "warnings", "source", "model"):
        assert key in insp
    assert insp["source"] == "processed" and insp["model"] == "mock"
    assert insp["durationSec"] == pytest.approx(6.0, abs=0.1)
    statuses = ("ok", "monitor", "plan_repair", "urgent", "escalate")
    assert insp["schemaVersion"] == 2
    assert data["pipe"]["status"] in statuses and data["pipe"]["reason"]
    assert data["sections"] and all(s["status"] in statuses and "action" not in s for s in data["sections"])
    assert len(data["cracks"]) >= 1
    for crack in data["cracks"]:  # FR-005: engine facts on every crack
        assert crack["status"] in statuses and crack["reason"] and crack["defectId"].startswith("D-")
        assert (crack["clock"] is None) == (crack["clockFrom"] is None) == (crack["clockTo"] is None)
        assert crack["clock"] is not None or crack["positionNote"]
        assert client.get(crack["annotatedFrameUrl"]).status_code == 200
    c = data["cracks"][0]
    assert 0 <= c["confidence"] <= 1 and c["frameUrl"].endswith(".jpg")

    r = client.get(insp["processedVideoUrl"], headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.content) == 10
    assert client.get(c["frameUrl"]).status_code == 200
    assert any(i["id"] == insp_id for i in client.get("/api/inspections").json())


def test_video_only_upload_uses_assumed_route_and_speed(client, short_video):
    with short_video.open("rb") as video:
        response = client.post(
            "/api/inspections",
            files={"video": ("clip.mp4", video, "video/mp4")},
        )
    assert response.status_code == 201, response.text

    insp_id = response.json()["id"]
    status = wait_done(client, insp_id)
    assert status["state"] == "done", status

    data = client.get(f"/api/inspections/{insp_id}").json()
    inspection = data["inspection"]
    assert inspection["speedMps"] == pytest.approx(0.1)
    points = inspection["route"]["points"]
    assert points[0] == pytest.approx([0, 0])
    assert points[1] == pytest.approx([0.6, 0], abs=0.02)
    assert inspection["routeLengthM"] == pytest.approx(0.6, abs=0.02)
    assert not any("speed" in w or "robot" in w for w in inspection["warnings"])  # dropped 2026-11-29


def test_bad_route_names_line(client, short_video):
    with short_video.open("rb") as v:
        r = client.post(
            "/api/inspections",
            files={"video": ("clip.mp4", v, "video/mp4"), "route": ("route.csv", b"x,y\n0,0\nabc,1\n", "text/csv")},
            data={"speedMps": "0.25"},
        )
    assert r.status_code == 400
    assert "Route line 3" in r.json()["detail"]


def test_bad_speed_and_type(client):
    r = client.post(
        "/api/inspections",
        files={"video": ("clip.txt", b"nope", "text/plain"), "route": ("route.csv", ROUTE, "text/csv")},
        data={"speedMps": "0.25"},
    )
    assert r.status_code == 400 and "MP4" in r.json()["detail"]
    r = client.post(
        "/api/inspections",
        files={"video": ("clip.mp4", b"x", "video/mp4"), "route": ("route.csv", ROUTE, "text/csv")},
        data={"speedMps": "0"},
    )
    assert r.status_code == 400 and "speed" in r.json()["detail"]
    r = client.post(
        "/api/inspections",
        files={"video": ("clip.mp4", b"x", "video/mp4"), "route": ("route.csv", ROUTE, "text/csv")},
        data={"speedMps": "12"},
    )
    assert r.status_code == 400 and "at most 10" in r.json()["detail"]


def test_empty_video_refused_and_nothing_created(client):
    r = client.post(
        "/api/inspections",
        files={"video": ("empty.mp4", b"", "video/mp4"), "route": ("route.csv", ROUTE, "text/csv")},
        data={"speedMps": "0.25"},
    )
    assert r.status_code == 400 and "empty.mp4" in r.json()["detail"] and "empty" in r.json()["detail"]
    assert client.get("/api/inspections").json() == []


def test_unknown_and_not_ready(client):
    assert client.get("/api/inspections/nope").status_code == 404
    assert client.get("/files/nope/original.mp4").status_code == 404


def test_model_endpoints(client):
    assert client.get("/api/model").json()["loaded"] is True
    r = client.post("/api/model/test")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert float(r.headers["x-score"]) > 0.5

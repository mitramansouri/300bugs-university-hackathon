"""US2: API smoke test with FakeAI (no network): run, what-if, opinion, frames, chat SSE."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from pipe_analysis import config, fake, server
from pipe_analysis.ai.client import FakeAI
from pipe_analysis.cli import run_analyze

SCRIPT = [
    [{"type": "text", "text": "Let me look."},
     {"type": "tool_use", "id": "t1", "name": "list_defects", "input": {"status": None, "change": None}}],
    [{"type": "tool_use", "id": "t2", "name": "view_frame", "input": {"defect_id": "D-002", "kind": "annotated"}},
     {"type": "tool_use", "id": "t3", "name": "what_if",
      "input": {"overrides": [{"key": "rules.span_repair_deg", "value": 130}]}}],
    [{"type": "text", "text": "The worst defect is D-002 at 7.0 m."}],
]


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("srv")
    data = fake.generate(tmp / "fake", 42)
    _, out_a = run_analyze(data / "run_A/coco.json", data / "run_A/images", data / "run_A/run.json",
                           out=tmp / "out/run_A")
    _, out_b = run_analyze(data / "run_B/coco.json", data / "run_B/images", data / "run_B/run.json",
                           previous=out_a / "defects.json", out=tmp / "out/run_B", ai=True, ai_client=FakeAI())
    ai = FakeAI(chat_script=SCRIPT)
    srv = server.make_server(server.App(out_b, config.load_config(), ai), "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", out_b, ai
    srv.shutdown()


def req(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def sse(raw: bytes):
    out = []
    for block in raw.decode().strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_run_and_defect(base):
    url, _, _ = base
    code, headers, body = req(url + "/api/run")
    run = json.loads(body)
    assert code == 200 and run["api_version"] == "1" and run["schema_version"] == "1.1"
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert len(run["defects"]) == 4
    assert req(url + "/api/defects/D-999")[0] == 404


def test_whatif_and_files_unchanged(base):
    url, out_b, _ = base
    before = (out_b / "defects.json").read_bytes()
    code, _, body = req(url + "/api/whatif", {"overrides": {"rules.span_repair_deg": 130}})
    res = json.loads(body)
    assert code == 200 and res["pipe_status"] == {"old": "urgent", "new": "plan_repair"}
    assert req(url + "/api/whatif", {"overrides": {"rules.bogus": 1}})[0] == 400
    assert (out_b / "defects.json").read_bytes() == before


def test_frames(base):
    url, _, _ = base
    code, headers, body = req(url + "/api/frames/B_frame_0028.png?kind=annotated")
    assert code == 200 and headers["Content-Type"] == "image/png" and body[:4] == b"\x89PNG"
    assert req(url + "/api/frames/B_frame_0028.png?kind=crop&defect=D-002")[0] == 200
    assert req(url + "/api/frames/nope.png")[0] == 404


def test_opinion_requested_and_cached(base):
    url, out_b, ai = base
    code, _, body = req(url + "/api/defects/D-003/opinion", {})
    op = json.loads(body)
    assert code == 200 and op["status"] == "done" and op["origin"] == "cached"  # same case file as analyze
    code, _, body = req(url + "/api/defects/D-002/opinion", {})
    op = json.loads(body)
    assert op["status"] == "done" and op["selected_because"] == "requested"
    stored = json.loads((out_b / "defects.json").read_text(encoding="utf-8"))
    assert stored["defects"][1]["ai_opinion"]["status"] == "done"
    assert stored["defects"][1]["status"] == "urgent"


def test_chat_stream(base):
    url, _, _ = base
    code, headers, body = req(url + "/api/chat", {"scope": "run", "message": "What is the worst defect?"})
    assert code == 200 and headers["Content-Type"].startswith("text/event-stream")
    events = sse(body)
    types = [t for t, _ in events]
    assert types.index("tool_call") < types.index("tool_result") < len(types) - 1
    assert "frame" in types and types[-1] == "done"
    assert any(t == "text" for t in types[types.index("tool_result"):])
    results = {d["name"]: d for t, d in events if t == "tool_result"}
    assert "D-002 urgent → plan_repair" in results["what_if"]["summary"]
    done = events[-1][1]
    assert done["cited_defects"] == ["D-002"] and done["tool_rounds"] == 2
    code, _, body = req(url + "/api/chat", {"scope": "defect:D-999", "message": "hi"})
    assert code == 400

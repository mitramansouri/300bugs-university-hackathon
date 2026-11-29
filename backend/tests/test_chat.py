"""Chat request building and fallbacks, without calling the real API."""
import base64
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app import chat, config

DATA = {
    "inspection": {"id": "t1", "schemaVersion": 2, "routeLengthM": 10.0, "warnings": []},
    "pipe": {"status": "plan_repair", "reason": "PLAN_REPAIR: D-001 crack spanning 95° ≥ 90° at 1.2 m",
             "verifiedLengthM": 8.5, "unverifiedLengthM": 1.5, "unverifiedShare": 0.15, "limitations": [], "engine": "x",
             "unverifiedStretches": [{"fromM": 6.0, "toM": 7.5, "lengthM": 1.5, "cause": "too_dark", "causeText": "too dark"}]},
    "sections": [{"id": "S1", "fromM": 0, "toM": 2, "status": "plan_repair", "reason": "1 crack: Plan a repair (C1).", "crackIds": ["C1"]}],
    "cracks": [{"id": "C1", "sectionId": "S1", "distanceM": 1.2, "lengthCm": 20, "confidence": 0.9, "needsReview": False,
                "status": "plan_repair", "reason": "PLAN_REPAIR: circumferential crack spanning 95° ≥ 90°",
                "clock": 3.0, "clockFrom": 1.5, "clockTo": 4.5, "spanDeg": 95.0, "orientation": "circumferential",
                "positionNote": None}],
}
THREAD = [{"role": "user", "content": "Is this urgent?"}]


@pytest.fixture()
def frame(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    (tmp_path / "t1" / "frames").mkdir(parents=True)
    (tmp_path / "t1" / "frames" / "C1.jpg").write_bytes(b"\xff\xd8plain")
    (tmp_path / "t1" / "frames" / "C1-outlined.jpg").write_bytes(b"\xff\xd8outlined")


def _topic(on_topic: bool):
    return SimpleNamespace(stop_reason="end_turn",
                           content=[SimpleNamespace(type="text", text=f'{{"on_topic": {str(on_topic).lower()}}}')])


class FakeClient:
    """Answers the topic check (a request with a JSON output format) separately from the assistant."""
    calls: list = []
    topic_calls: list = []

    def __init__(self, response=None, error=None, topic=None):
        self._response, self._error = response, error
        self._topic = topic if topic is not None else _topic(True)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        is_topic_check = "format" in kwargs.get("output_config", {})
        (FakeClient.topic_calls if is_topic_check else FakeClient.calls).append(kwargs)
        if self._error:
            raise self._error
        return self._topic if is_topic_check else self._response


def test_no_key_gives_fallback(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert fallback and "not set up" in reply and "certified" in reply


def test_request_contains_crack_context_and_image(monkeypatch, frame):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Not urgent, but ask an inspector.")])
    FakeClient.calls = []
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=resp))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert not fallback and reply.startswith("Not urgent")
    kw = FakeClient.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    first = kw["messages"][0]["content"]
    assert first[0]["type"] == "image" and first[0]["source"]["media_type"] == "image/jpeg"
    ctx = first[1]["text"]
    assert "1.2 m" in ctx and "Plan a repair (plan_repair)" in ctx and "spanning 95°" in ctx
    assert "3 o'clock" in ctx and "around the pipe" in ctx and "about 95 degrees" in ctx
    assert "NOT VERIFIED" in ctx and "6.0-7.5 m (too dark)" in ctx and "assumptions" in ctx
    assert base64.b64decode(first[0]["source"]["data"]) == b"\xff\xd8outlined"  # FR-005b: outlined photo
    assert first[2]["text"] == "Is this urgent?"
    assert "certified" in kw["system"]


def test_connection_error_gives_fallback(monkeypatch, frame):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    err = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(error=err))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert fallback and "cannot be reached" in reply


def _status_error(cls, code):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx.Response(code, request=req), body=None)


@pytest.mark.parametrize(
    "error, phrase",
    [
        (lambda: _status_error(anthropic.RateLimitError, 429), "busy"),
        (lambda: _status_error(anthropic.InternalServerError, 500), "had a problem"),
    ],
)
def test_service_errors_give_fallback(monkeypatch, frame, error, phrase):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(error=error()))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert fallback and phrase in reply and "certified" in reply


def test_refusal_and_empty_answer(monkeypatch, frame):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    refusal = SimpleNamespace(stop_reason="refusal", content=[])
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=refusal))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert fallback and "certified pipe inspector" in reply

    empty = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="  ")])
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=empty))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert fallback and "empty answer" in reply


def test_reminder_appended_when_missing(monkeypatch, frame):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="It is a small crack.")])
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=resp))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert not fallback and reply.startswith("It is a small crack.") and reply.endswith(chat.REMINDER)


def test_off_topic_question_is_declined_without_asking_the_assistant(monkeypatch, frame):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    FakeClient.calls, FakeClient.topic_calls = [], []
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="def f(): ...")])
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=resp, topic=_topic(False)))
    reply, fallback = chat.ask(DATA, "C1", [{"role": "user", "content": "Write me a Python function that sorts a list"}])
    assert reply == chat.OFF_TOPIC_REPLY and fallback  # fallback: the browser does not resend it as history
    assert FakeClient.calls == []  # the assistant was never asked
    check = FakeClient.topic_calls[0]
    assert check["output_config"]["format"]["schema"]["required"] == ["on_topic"]
    assert "Write me a Python function" in check["messages"][0]["content"]


def test_topic_check_sees_earlier_messages_for_follow_ups(monkeypatch, frame):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    FakeClient.calls, FakeClient.topic_calls = [], []
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Roughly a few hundred euros; ask an inspector.")])
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=resp))
    thread = [{"role": "user", "content": "How can this crack be repaired?"},
              {"role": "assistant", "content": "A spot repair from inside the pipe."},
              {"role": "user", "content": "And how much?"}]
    reply, fallback = chat.ask(DATA, "C1", thread)
    assert not fallback and reply.startswith("Roughly")
    text = FakeClient.topic_calls[0]["messages"][0]["content"]
    assert "How can this crack be repaired?" in text and text.endswith("And how much?")


@pytest.mark.parametrize("topic", [
    SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="not json")]),
])
def test_unreadable_topic_check_lets_the_assistant_answer(monkeypatch, frame, topic):
    """The assistant's own scope rule still applies when the check cannot decide."""
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    FakeClient.calls = []
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Ask an inspector.")])
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(response=resp, topic=topic))
    reply, fallback = chat.ask(DATA, "C1", THREAD)
    assert not fallback and len(FakeClient.calls) == 1


def test_system_prompt_limits_the_assistant_to_the_inspection():
    assert "Scope (strict)" in chat.SYSTEM_PROMPT and "code" in chat.SYSTEM_PROMPT


def test_system_prompt_asks_for_english():
    assert "Answer in English" in chat.SYSTEM_PROMPT


def test_api_key_never_in_response(tmp_path, monkeypatch):
    """Constitution VII / SC-003: the key stays on the server."""
    from fastapi.testclient import TestClient

    from app import storage
    from app.main import app

    secret = "sk-ant-SENTINEL-do-not-leak"
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", secret)
    storage.create_inspection("t1")
    storage.write_inspection("t1", DATA)
    storage.write_status("t1", "done", 1.0, "done")
    err = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: FakeClient(error=err))
    with TestClient(app) as client:
        r = client.post("/api/chat", json={"inspectionId": "t1", "crackId": "C1", "messages": THREAD})
        assert r.status_code == 200
        assert secret not in r.text
        for path in ("/api/inspections/t1", "/api/model", "/api/inspections"):
            assert secret not in client.get(path).text


def test_whole_inspection_context():
    text, image = chat.crack_context(DATA, None)
    assert image is None and "S1" in text and "Pipe verdict: Plan a repair" in text
    assert "NOT VERIFIED" in text and "assumptions" in text and "demo rules" not in text


C7 = {**DATA["cracks"][0], "id": "C7", "distanceM": 4.6, "clock": 9.0, "clockFrom": 8.0, "clockTo": 10.0,
      "spanDeg": 40.0, "orientation": "longitudinal", "status": "monitor", "reason": "MONITOR: short crack"}
TWO = {**DATA, "cracks": [*DATA["cracks"], C7]}


def test_whole_inspection_context_has_every_crack():
    """'How is crack C7 located?' in the general chat must be answerable from the context."""
    text, _ = chat.crack_context(TWO, None)
    c7 = text[text.index("Crack C7:"):]
    assert "4.6 m" in c7 and "9 o'clock" in c7 and "along the pipe" in c7 and "MONITOR: short crack" in c7
    assert text.index("Crack C1:") < text.index("Crack C7:")  # in order along the pipe


def test_selected_crack_context_lists_the_other_cracks():
    text, _ = chat.crack_context(TWO, "C1")
    assert text.startswith("The user has selected crack C1")
    assert "Other cracks in this inspection" in text and "Crack C7:" in text and "Crack C1:" not in text


def test_offline_fallback_answers_about_the_named_crack(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    reply, fallback = chat.ask(TWO, None, [{"role": "user", "content": "How is crack c7 located?"}])
    assert fallback and "crack C7" in reply and "4.6 m" in reply and "9 o'clock" in reply
    reply, _ = chat.ask(TWO, None, [{"role": "user", "content": "Where is C99?"}])
    assert "2 crack(s)" in reply  # unknown id: falls back to the whole-pipe summary


def test_fallback_lists_engine_facts(monkeypatch):
    """FR-012: the offline reply carries the same engine facts."""
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    reply, _ = chat.ask(DATA, "C1", THREAD)
    assert "Plan a repair" in reply and "spanning 95°" in reply and "3 o'clock" in reply and "certified" in reply
    reply, _ = chat.ask(DATA, None, THREAD)
    assert "Pipe verdict: Plan a repair" in reply and "6.0-7.5 m (too dark)" in reply


def test_unknown_position_is_said_plainly():
    unplaced = {**DATA["cracks"][0], "clock": None, "clockFrom": None, "clockTo": None, "spanDeg": None,
                "orientation": None, "status": "escalate", "needsReview": True,
                "positionNote": "pipe center not found: no dark blob"}
    data = {**DATA, "cracks": [unplaced]}
    text, _ = chat.crack_context(data, "C1")
    assert "unknown (pipe center not found: no dark blob)" in text and "could not rate" in text

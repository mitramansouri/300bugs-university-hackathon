"""Offline stand-in for the `openai` package, used only by tests (feature 010, research R9).

Tests put this folder first on the PYTHONPATH of the child process, so the REAL vendored script
backend/model_slot/sam3/sam3_api.py runs unchanged, with no network and no real key. It imitates the
two calls the script makes (`files.create`, `responses.stream`) and answers in SAM 3.1's text format
with canonical one-bit masks.

Environment switches:
  FAKE_SAM3_MODE      ok | empty | auth | connection | timeout | garbage | incomplete | slow | leak | replay
  FAKE_SAM3_FRAMES    frames with a crack outline, e.g. "2-5" (default "2-5")
  FAKE_SAM3_NO_SCORE  "1" to omit the confidence values
  FAKE_SAM3_OBJECTS   several tracked objects, "id:frames" comma-separated, e.g. "1:2-5,2:8-9"
                      (feature 012); the first is drawn across the middle, the others higher up
  FAKE_SAM3_REPLAY    with MODE=replay: path of a saved sam3/raw_api_output.txt to answer with
"""
from __future__ import annotations

import os
import time
from types import SimpleNamespace

import cv2
from meta_sam_parser._mask_codec import _encode_raster


class OpenAIError(Exception):
    pass


class AuthenticationError(OpenAIError):
    pass


class APIConnectionError(OpenAIError):
    pass


class APITimeoutError(APIConnectionError):
    pass


def _frames() -> range:
    lo, _, hi = os.environ.get("FAKE_SAM3_FRAMES", "2-5").partition("-")
    return range(int(lo), int(hi or lo) + 1)


def _span(text: str) -> range:
    lo, _, hi = text.partition("-")
    return range(int(lo), int(hi or lo) + 1)


def _objects() -> list[tuple[int, range]]:
    """FAKE_SAM3_OBJECTS "1:2-5,2:8-9" -> [(1, 2..5), (2, 8..9)]; default: object 1 on FAKE_SAM3_FRAMES."""
    spec = os.environ.get("FAKE_SAM3_OBJECTS", "").strip()
    if not spec:
        return [(1, _frames())]
    out = []
    for item in spec.split(","):
        obj, _, frames = item.strip().partition(":")
        out.append((int(obj), _span(frames)))
    return out


def _outline(obj: int, slot: int, width: int, height: int, box_c: str, mask_c: str) -> str:
    """A 4 px horizontal line across the middle half; slot 0 at mid-height, later slots higher up."""
    cy = height // 2 if slot == 0 else max(8, height // 2 - slot * max(10, height // 5))
    x1, x2 = width // 4, 3 * width // 4 - 1
    y1, y2 = cy - 8, cy + 7
    mw, mh = x2 - x1 + 1, y2 - y1 + 1
    raster = bytes(1 if 6 <= r <= 9 else 0 for r in range(mh) for _ in range(mw))
    payload = _encode_raster(raster, mw, mh)
    return (f"{obj}<|box;x1={x1};y1={y1};x2={x2};y2={y2};w={width};h={height}{box_c}|>"
            f"<|mask;data={mh},{mw},{payload}{mask_c}|>")


def answer_text(width: int, height: int) -> str:
    """Outlines per frame in SAM 3.1's text format: `<Nf>` then one `id<|box|><|mask|>` per object."""
    no_score = os.environ.get("FAKE_SAM3_NO_SCORE") == "1"
    box_c = "" if no_score else ";c=0.9"
    mask_c = "" if no_score else ";c=0.85"
    objects = _objects()
    frames = sorted({f for _, span in objects for f in span})
    return "".join(
        f"<{f}f>" + "".join(_outline(obj, slot, width, height, box_c, mask_c)
                            for slot, (obj, span) in enumerate(objects) if f in span)
        for f in frames
    )


class _Stream:
    def __init__(self, events):
        self._events = events

    def __enter__(self):
        return iter(self._events)

    def __exit__(self, *exc):
        return False


class OpenAI:
    def __init__(self, api_key=None, base_url=None, timeout=None, max_retries=None):
        self.api_key = api_key
        self.size = (64, 48)
        self.files = SimpleNamespace(create=self._create)
        self.responses = SimpleNamespace(stream=self._stream)

    def _create(self, file, purpose):
        cap = cv2.VideoCapture(file.name)
        self.size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        cap.release()
        return SimpleNamespace(id="file-fake")

    def _stream(self, model, input, metadata):
        mode = os.environ.get("FAKE_SAM3_MODE", "ok")
        if mode == "auth":
            raise AuthenticationError("Error code: 401 - invalid api key")
        if mode == "connection":
            raise APIConnectionError("Connection error.")
        if mode == "timeout":
            raise APITimeoutError("Request timed out.")
        if mode == "leak":
            print(f"debug: using key {self.api_key}", flush=True)
            raise OpenAIError(f"something broke for key {self.api_key}")
        if mode == "slow":
            time.sleep(60)
        done = [SimpleNamespace(type="response.completed")]
        if mode == "empty":
            return _Stream(done)
        if mode == "replay":  # a saved real answer (feature 012 research R6)
            with open(os.environ["FAKE_SAM3_REPLAY"], encoding="utf-8") as fh:
                saved = fh.read()
            return _Stream([SimpleNamespace(type="response.output_text.delta", delta=saved)] + done)
        if mode == "garbage":
            return _Stream([SimpleNamespace(type="response.output_text.delta", delta="<0f>1<|box;x1=1|><|mask;data=x|>")] + done)
        text = SimpleNamespace(type="response.output_text.delta", delta=answer_text(*self.size))
        if mode == "incomplete":
            return _Stream([text])
        return _Stream([text] + done)

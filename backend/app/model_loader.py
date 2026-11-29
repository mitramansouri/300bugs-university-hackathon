"""Loads the detector chosen by PIPESCOUT_MODEL and keeps its state
(data-model.md Detector.name, Detector.loaded, Detector.error, Detector.msPerFrame; feature 010 adds
Detector.cloud: true when the video is sent to a cloud model such as SAM 3.1)."""
from __future__ import annotations

import logging
import threading
import traceback
from typing import Any

from . import config

log = logging.getLogger("pipescout.model")
_lock = threading.Lock()
DISPLAY_NAMES = {"sam3": "SAM 3.1"}  # shown even when the model failed to load
CLOUD_MODELS = {"sam3"}


def _initial() -> dict[str, Any]:
    choice = config.PIPESCOUT_MODEL
    return {"model": None, "name": DISPLAY_NAMES.get(choice, choice), "loaded": False, "error": None,
            "msPerFrame": None, "cloud": choice in CLOUD_MODELS}


_state: dict[str, Any] = _initial()


def _load() -> None:
    try:
        if config.PIPESCOUT_MODEL == "real":
            from model_slot.adapter import CrackModel

            model = CrackModel(str(config.WEIGHTS_DIR))
        elif config.PIPESCOUT_MODEL == "sam3":
            from model_slot.sam3_model import Sam3CrackModel

            model = Sam3CrackModel(script=config.SAM3_SCRIPT, api_key=config.META_API_KEY,
                                   prompt=config.SAM3_PROMPT, timeout_sec=config.SAM3_TIMEOUT_SEC)
        else:
            from model_slot.mock_model import MockCrackModel

            model = MockCrackModel()
        _state.update(model=model, name=getattr(model, "name", config.PIPESCOUT_MODEL), loaded=True, error=None,
                      cloud=bool(getattr(model, "cloud", False)))
        log.info("Detector loaded: %s", _state["name"])
    except Exception as exc:  # the rest of the app must keep working (spec US3-AS3)
        log.error("Detector failed to load:\n%s", traceback.format_exc())
        # Models with plain messages (e.g. SAM 3.1) are shown as is; others keep the exception name.
        error = str(exc) if getattr(exc, "plain", False) else f"{type(exc).__name__}: {exc}"
        _state.update(model=None, loaded=False, error=error)


def reset() -> None:
    """Forget the loaded detector so the next call loads it again (tests; settings changed)."""
    with _lock:
        _state.clear()
        _state.update(_initial())


def get_model():
    """Return the loaded model or raise RuntimeError with the load error."""
    with _lock:
        if _state["model"] is None and _state["error"] is None:
            _load()
        if _state["model"] is None:
            raise RuntimeError(f"The crack detector is not loaded: {_state['error']}")
        return _state["model"]


def status() -> dict:
    with _lock:
        if _state["model"] is None and _state["error"] is None:
            _load()
        return {k: _state[k] for k in ("name", "loaded", "error", "msPerFrame", "cloud")}


def record_ms_per_frame(ms: float) -> None:
    _state["msPerFrame"] = round(ms, 2)

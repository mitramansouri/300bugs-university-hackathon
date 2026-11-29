import sys
from pathlib import Path

# Make `app` and `model_slot` importable when running `pytest` from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def offline_models(monkeypatch):
    """Tests never use the model or keys picked in backend/.env: the mock model is the default and the
    Meta and Anthropic keys are empty, so no test can reach a cloud service. SAM 3.1 and chat tests opt
    in with their own fakes."""
    from app import config, model_loader

    monkeypatch.setattr(config, "PIPESCOUT_MODEL", "mock")
    monkeypatch.setattr(config, "META_API_KEY", "")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    model_loader.reset()
    yield
    model_loader.reset()

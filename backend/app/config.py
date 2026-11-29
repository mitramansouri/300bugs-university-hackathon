"""All tunable settings in one place. Every value can be overridden by an environment
variable of the same name (or in backend/.env)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def _s(name: str, default: str) -> str:
    return os.getenv(name, default)


# Paths
DATA_DIR = Path(_s("PIPESCOUT_DATA_DIR", str(REPO_DIR / "data" / "inspections")))
MODEL_SLOT_DIR = BACKEND_DIR / "model_slot"
WEIGHTS_DIR = MODEL_SLOT_DIR / "weights"
SAMPLES_DIR = REPO_DIR / "samples"
PIPE_ANALYSIS_DIR = Path(_s("PIPE_ANALYSIS_DIR", str(REPO_DIR / "pipe-analysis")))  # vendored rating engine

# Detector
PIPESCOUT_MODEL = _s("PIPESCOUT_MODEL", "mock")  # mock | real | sam3
MODEL_FPS = _f("MODEL_FPS", 5)                  # frames per second sent to the model
MODEL_MAX_SIDE = int(_f("MODEL_MAX_SIDE", 512))  # longest side of a frame given to the model

# SAM 3.1 cloud model (feature 010, PIPESCOUT_MODEL=sam3). The key is a secret: backend/.env only.
META_API_KEY = os.getenv("META_API_KEY", "")
SAM3_PROMPT = _s("SAM3_PROMPT", "crack")
SAM3_SCRIPT = Path(_s("SAM3_SCRIPT", str(MODEL_SLOT_DIR / "sam3" / "sam3_api.py")))  # vendored, unchanged
SAM3_TIMEOUT_SEC = _f("SAM3_TIMEOUT_SEC", 1800)  # wall-clock limit for one script run

# Crack extraction (data-model.md FrameScore)
SCORE_THRESHOLD = _f("SCORE_THRESHOLD", 0.5)
AREA_THRESHOLD = _f("AREA_THRESHOLD", 0.002)
MASK_PIXEL_THRESHOLD = _f("MASK_PIXEL_THRESHOLD", 0.5)
MERGE_GAP_SEC = _f("MERGE_GAP_SEC", 0.5)
MIN_EVENT_SEC = _f("MIN_EVENT_SEC", 0.3)
REVIEW_THRESHOLD = _f("REVIEW_THRESHOLD", 0.6)
VIEW_DEPTH_M = _f("VIEW_DEPTH_M", 0.0)

# Crack rating engine (feature 009; engine thresholds live in pipe-analysis/config/thresholds.toml)
ANALYSIS_FPS = _f("ANALYSIS_FPS", 2.5)                    # frames per second given to the engine
ANALYSIS_MAX_SIDE = int(_f("ANALYSIS_MAX_SIDE", 640))     # engine thresholds were tuned on 640 px frames
OVERLAY_DIFF_THRESHOLD = _f("OVERLAY_DIFF_THRESHOLD", 40)  # imports: grey-level change that counts as overlay

# Sections and warnings
SECTION_LENGTH_M = _f("SECTION_LENGTH_M", 2.0)
MISMATCH_RATIO = _f("MISMATCH_RATIO", 0.10)
DEFAULT_SPEED_MPS = _f("DEFAULT_SPEED_MPS", 0.1)

# Uploads
MAX_UPLOAD_BYTES = int(_f("MAX_UPLOAD_BYTES", 2 * 1024**3))
ALLOWED_VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv"}

# Assistant
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CHAT_MODEL = _s("CHAT_MODEL", "claude-opus-5-5")

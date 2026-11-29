"""Frame quality: usable / too_dark / blurred / unknown (research R5). Frames are flagged, never dropped."""

from __future__ import annotations

import cv2
import numpy as np

from pipe_analysis.models import FrameQuality


def assess_quality(gray: np.ndarray | None, cfg: dict) -> tuple[FrameQuality, str]:
    q = cfg["quality"]
    if gray is None:
        return FrameQuality.UNKNOWN, "image file missing or unreadable"
    mean = float(gray.mean())
    if mean < q["dark_mean"]:
        return FrameQuality.TOO_DARK, f"mean brightness {mean:.0f} < {q['dark_mean']}"
    h, w = gray.shape[:2]
    small = cv2.resize(gray, (640, max(1, round(h * 640 / w)))) if w != 640 else gray
    var = float(cv2.Laplacian(small, cv2.CV_64F).var())
    if var < q["blur_var"]:
        return FrameQuality.BLURRED, f"sharpness (Laplacian variance) {var:.0f} < {q['blur_var']}"
    return FrameQuality.USABLE, "ok"

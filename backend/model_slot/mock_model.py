"""Stand-in crack detector (research R3). Deterministic classical computer vision: thin dark
lines (cracks) are highlighted with a morphological black-hat filter. It follows exactly the
same contract as the real model in adapter.py, so the rest of the app can't tell them apart."""
from __future__ import annotations

import cv2
import numpy as np


class MockCrackModel:
    name = "mock"

    def __init__(self, weights_dir: str | None = None) -> None:
        self._kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))

    def predict(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, float]:
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (3, 3), 0)
        blackhat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, self._kernel).astype(np.float32)
        # Lines more than ~12 grey levels darker than their surroundings start to count.
        mask = np.clip((blackhat - 12.0) / 40.0, 0.0, 1.0)
        strong = mask >= 0.5
        if strong.mean() < 0.0005:
            score = float(min(0.3, mask.max() * 0.3))
        else:
            score = float(mask[strong].mean())
        return mask, score

"""Synthetic forward-looking pipe footage for the demo inspection (research R4) and the
"Test model" sample frame. Not used for real inspections."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

W, H = 640, 360
CX, CY = W / 2, H / 2
F_R0 = 150.0          # focal length (px) x pipe radius (m): wall at distance z has radius F_R0/z px
Z_NEAR, Z_FAR = 0.42, 9.0


@dataclass(frozen=True)
class DrawnCrack:
    start_m: float     # where the crack starts along the pipe
    length_m: float    # how far it runs along the pipe
    angle: float       # position around the pipe wall (radians, 0 = right, pi/2 = bottom)
    contrast: float    # how much darker than the wall (grey levels); low = faint
    seed: int


DEMO_CRACKS = [
    DrawnCrack(2.6, 0.25, -0.6, 70, 1),
    DrawnCrack(5.3, 0.15, 2.2, 70, 2),
    DrawnCrack(6.6, 0.30, 0.9, 75, 3),
    DrawnCrack(7.9, 0.35, -2.4, 75, 4),
    DrawnCrack(10.4, 0.40, 3.0, 36, 5),   # faint: should come out as "needs expert review"
    DrawnCrack(12.4, 1.10, -1.2, 80, 6),
]


def _background() -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot(xx - CX, yy - CY)
    level = 18.0 + 125.0 * np.clip(r / 330.0, 0.0, 1.0)
    tint = np.array([0.78, 0.9, 1.0], dtype=np.float32)  # B, G, R: brownish concrete
    return level[..., None] * tint


_BG = _background()


def render_frame(position_m: float, frame_idx: int, cracks: list[DrawnCrack] = DEMO_CRACKS) -> np.ndarray:
    img = _BG.copy()
    center = (int(CX), int(CY))

    rings = np.zeros((H, W), np.float32)
    for k in range(int(position_m) + 1, int(position_m + Z_FAR) + 1):
        z = k - position_m
        if z < Z_NEAR:
            continue
        r = F_R0 / z
        amp = 35.0 * float(np.clip((r - 40.0) / 100.0, 0.0, 1.0))  # far joints fade out
        if amp > 0:
            cv2.circle(rings, center, int(r), amp, max(1, int(round(5 / z))), lineType=cv2.LINE_AA)
    img += rings[..., None]

    dark = np.zeros((H, W), np.float32)
    for c in cracks:
        offsets = np.random.default_rng(c.seed).normal(0.0, 0.05, 13)
        pts = []
        for i, s in enumerate(np.linspace(c.start_m, c.start_m + c.length_m, 13)):
            z = s - position_m
            if z < Z_NEAR or z > Z_FAR:
                pts.append(None)
                continue
            radius = F_R0 / z
            a = c.angle + offsets[i]
            pts.append((CX + radius * np.cos(a), CY + radius * np.sin(a), z))
        for p, q in zip(pts, pts[1:]):
            if p is None or q is None:
                continue
            thickness = max(1, int(round(5.5 / ((p[2] + q[2]) / 2))))
            cv2.line(dark, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])), c.contrast, thickness, lineType=cv2.LINE_AA)
    img -= dark[..., None]

    img += np.random.default_rng(frame_idx).normal(0.0, 3.0, (H, W, 1)).astype(np.float32)
    return np.clip(img, 0, 255).astype(np.uint8)


def sample_frame() -> np.ndarray:
    """A frame with a clear crack close to the camera, for the "Test model" button."""
    return render_frame(DEMO_CRACKS[0].start_m - 0.8, 0)

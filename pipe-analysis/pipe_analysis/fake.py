"""Synthetic tunnel-view inspection runs with known ground truth (research R16).

Perspective model: a point on the pipe wall at depth z metres ahead of the camera appears at
radius K / z pixels from the far-end centre. A crack at pipe distance d is seen from camera
positions d - 0.75 ... d (depth 1.0 ... 0.25 m); the closest frame (camera at d) is the best one.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

W, H = 640, 480
K = 55.0          # px * m: wall radius in the image at depth z is K / z
Z_BEST = 0.25     # depth of the crack's near end at the best frame
Z_MAX = 1.0       # farthest depth at which a crack is still drawn
STEP_M = 0.25
LENGTH_M = 20.0
PIPE_ID = "PIPE-DEMO-01"
DIAMETER_MM = 300


@dataclass
class FakeCrack:
    name: str
    d_m: float
    # polylines in pipe-surface coordinates: (angle deg clockwise from 12, axial offset m)
    polylines: list[list[tuple[float, float]]]
    thickness_px: int  # line thickness at the best frame


def arc(name, d_m, clock, span_deg, thickness):
    c = clock * 30.0
    pts = [(a, 0.0) for a in np.linspace(c - span_deg / 2, c + span_deg / 2, 60)]
    return FakeCrack(name, d_m, [pts], thickness)


def radial(name, d_m, clock, length_m, thickness):
    a = clock * 30.0
    pts = [(a, t) for t in np.linspace(0.0, length_m, 30)]
    return FakeCrack(name, d_m, [pts], thickness)


def y_crack(name, d_m, clock, thickness):
    a = clock * 30.0

    def seg(p, q, n=25):
        return [(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for t in np.linspace(0, 1, n)]

    junction = (a, 0.15)
    return FakeCrack(name, d_m, [
        seg((a, 0.35), junction),
        seg(junction, (a - 22, 0.0)),
        seg(junction, (a + 22, 0.0)),
    ], thickness)


def run_a_cracks() -> list[FakeCrack]:
    return [
        arc("hairline_3m", 3.0, 10, 15, 1),          # -> ok
        arc("arc_7m", 7.0, 3, 100, 3),               # -> plan_repair
        radial("longitudinal_12m", 12.0, 8, 0.4, 3),  # -> monitor
        arc("arc_16m", 16.0, 6, 60, 3),              # -> monitor, disappears in run B
    ]


def run_b_cracks() -> list[FakeCrack]:
    return [
        arc("hairline_3m", 3.0, 10, 15, 1),
        arc("arc_7m", 7.0, 3, 125, 3),               # grown 25%
        y_crack("branching_10m", 10.0, 7, 3),        # new
        radial("longitudinal_12m", 12.0, 8, 0.4, 3),  # unchanged
    ]


def tunnel_background(rng, cx, cy, darken=1.0):
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.hypot(xx - cx, yy - cy)
    img = 15 + 185 * (1 - np.exp(-r / 80.0))
    img = img * darken + rng.normal(0, 8, (H, W))
    return img


def crack_mask(crack: FakeCrack, d_cam: float, cx: float, cy: float) -> np.ndarray | None:
    z_near = crack.d_m - d_cam + Z_BEST
    if not (Z_BEST - 1e-6 <= z_near <= Z_MAX + 1e-6):
        return None
    mask = np.zeros((H, W), np.uint8)
    thick = max(1, round(crack.thickness_px * Z_BEST / z_near))
    for line in crack.polylines:
        pts = []
        for ang, ax in line:
            r = K / (z_near + ax)
            t = math.radians(ang)
            pts.append((cx + r * math.sin(t), cy - r * math.cos(t)))
        cv2.polylines(mask, [np.round(np.array(pts)).astype(np.int32)], False, 255, thick)
    return mask if mask.any() else None


def mask_to_polygons(mask: np.ndarray) -> list[list[float]]:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polys = []
    for c in contours:
        if len(c) >= 3:
            polys.append([float(v) for v in c.reshape(-1)])
        else:  # tiny blob: use its bounding box so the polygon has >= 3 points
            x, y, w, h = cv2.boundingRect(c)
            polys.append([x, y, x + w, y, x + w, y + h, x, y + h])
    return polys


def make_run(out_dir: Path, prefix: str, label: str, cracks: list[FakeCrack], seed: int,
             dark_from_m: float | None = None, dark_to_m: float | None = None) -> None:
    rng = np.random.default_rng(seed)
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    images, annotations, frames = [], [], []
    n = int(round(LENGTH_M / STEP_M)) + 1
    ann_id = 1
    for i in range(n):
        d = round(i * STEP_M, 2)
        name = f"{prefix}_frame_{i:04d}.png"
        cx = W / 2 + rng.uniform(-8, 8)
        cy = H / 2 + rng.uniform(-8, 8)
        dark = dark_from_m is not None and dark_from_m <= d <= dark_to_m
        img = tunnel_background(rng, cx, cy, darken=0.2 if dark else 1.0)
        for crack in cracks:
            m = crack_mask(crack, d, cx, cy)
            if m is None:
                continue
            img[m > 0] *= 0.3
            annotations.append({
                "id": ann_id, "image_id": i + 1, "category_id": 1,
                "segmentation": mask_to_polygons(m),
                "score": round(float(rng.uniform(0.6, 0.95)), 2),
            })
            ann_id += 1
        cv2.imwrite(str(img_dir / name), np.clip(img, 0, 255).astype(np.uint8))
        images.append({"id": i + 1, "file_name": name, "width": W, "height": H})
        frames.append({"file_name": name, "timestamp_s": i * 0.5, "distance_m": d,
                       "distance_source": "synthetic"})
    coco = {"images": images, "categories": [{"id": 1, "name": "crack"}], "annotations": annotations}
    run = {"schema_version": "1.0", "pipe_id": PIPE_ID, "run_label": label,
           "inspection_date": f"{label}-11-28", "diameter_mm": DIAMETER_MM,
           "source": "synthetic", "frames": frames}
    (out_dir / "coco.json").write_text(json.dumps(coco, indent=1), encoding="utf-8")
    (out_dir / "run.json").write_text(json.dumps(run, indent=1), encoding="utf-8")


def generate(out: str | Path = "data/fake", seed: int = 42) -> Path:
    out = Path(out)
    make_run(out / "run_A", "A", "2025", run_a_cracks(), seed)
    make_run(out / "run_B", "B", "2026", run_b_cracks(), seed + 1, dark_from_m=17.0, dark_to_m=19.0)
    return out

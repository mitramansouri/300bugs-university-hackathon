"""View type and pipe-centre (dark far end) detection (research R6)."""

from __future__ import annotations

import cv2
import numpy as np

from pipe_analysis.models import Frame, FrameQuality, Mode, ViewType


def find_center(gray: np.ndarray, cfg: dict) -> tuple[tuple[float, float] | None, float | None, str]:
    """Return (center_xy, blob_radius_px, note). center is None when no valid dark blob exists."""
    pc = cfg["pipe_center"]
    h, w = gray.shape
    k = max(3, int(round(w * pc["blur_kernel_frac"])) | 1)
    blur = cv2.GaussianBlur(gray, (k, k), 0)
    thr = np.percentile(blur, pc["dark_percentile"])
    dark = (blur <= thr).astype(np.uint8)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(dark, 8)
    if n <= 1:
        return None, None, "pipe center not found: no dark blob"
    frac = pc["center_region_frac"] / 2
    # largest dark blob whose centroid lies in the central region (ignores black text overlays in corners)
    central = [j for j in range(1, n)
               if abs(cents[j][0] - w / 2) <= frac * w and abs(cents[j][1] - h / 2) <= frac * h]
    if not central:
        return None, None, "pipe center not found: darkest blob not near the image centre"
    i = max(central, key=lambda j: stats[j, cv2.CC_STAT_AREA])
    area = int(stats[i, cv2.CC_STAT_AREA])
    cx, cy = (float(v) for v in cents[i])
    share = area / (w * h)
    if not (pc["blob_area_min_frac"] <= share <= pc["blob_area_max_frac"]):
        return None, None, f"pipe center not found: dark blob area {share:.1%} outside expected range"
    blob = labels == i
    r = float(np.sqrt(area / np.pi))
    rk = max(3, int(round(r * pc["ring_width_rel"])) | 1)
    ring = cv2.dilate(blob.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rk + 1, 2 * rk + 1)))
    ring = ring.astype(bool) & ~blob
    contrast = float(blur[ring].mean() - blur[blob].mean()) if ring.any() else 0.0
    if contrast < pc["ring_contrast"]:
        return None, None, f"pipe center not found: far-end contrast {contrast:.0f} < {pc['ring_contrast']}"
    return (round(cx, 1), round(cy, 1)), r, None


def is_roughly_uniform(gray: np.ndarray, cfg: dict) -> bool:
    h, w = gray.shape
    k = max(3, int(round(w * cfg["pipe_center"]["blur_kernel_frac"])) | 1)
    return float(cv2.GaussianBlur(gray, (k, k), 0).std()) < cfg["pipe_center"]["uniform_std_max"]


def detect_view(frame: Frame, gray: np.ndarray | None, mode: Mode, cfg: dict) -> None:
    """Set frame.view / view_source / center_xy / center_note / r_far in place."""
    if gray is None or frame.quality in (FrameQuality.TOO_DARK, FrameQuality.UNKNOWN):
        frame.view = ViewType(frame.view_input) if frame.view_input == "close_up" else ViewType.UNKNOWN
        frame.view_source = "input" if frame.view_input else "detected"
        frame.center_note = "frame too dark" if frame.quality == FrameQuality.TOO_DARK else "no image"
        return
    if frame.view_input == "close_up":
        frame.view, frame.view_source = ViewType.CLOSE_UP, "input"
        return
    center, r, note = find_center(gray, cfg)
    frame.view_source = "input" if frame.view_input else "detected"
    if center is not None:
        frame.view, frame.center_xy, frame.r_far = ViewType.TUNNEL, center, r
        return
    frame.center_note = note
    expect_tunnel = mode == Mode.RUN or frame.view_input == "tunnel"
    if not expect_tunnel and is_roughly_uniform(gray, cfg):
        frame.view, frame.center_note = ViewType.CLOSE_UP, None
    else:
        frame.view = ViewType.UNKNOWN

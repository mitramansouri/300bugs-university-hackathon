"""Measurements of one crack mask (research R7-R10). Pure functions over numpy arrays."""

from __future__ import annotations

import math

import cv2
import numpy as np

from pipe_analysis.models import Geometry, ViewType

# ---------------------------------------------------------------- clock / span (R7)


def pixel_angles(ys: np.ndarray, xs: np.ndarray, cx: float, cy: float) -> np.ndarray:
    """Angle of each pixel clockwise from 12 o'clock, degrees in [0, 360)."""
    return np.degrees(np.arctan2(xs - cx, -(ys - cy))) % 360.0


def arc_of_angles(angles: np.ndarray) -> tuple[float, float, float]:
    """(start_deg, end_deg, span_deg) of the covered arc via the largest-gap method (wrap-safe)."""
    a = np.sort(angles)
    if a.size == 1:
        return float(a[0]), float(a[0]), 0.0
    gaps = np.diff(np.concatenate([a, [a[0] + 360.0]]))
    i = int(np.argmax(gaps))
    span = 360.0 - float(gaps[i])
    start = float(a[(i + 1) % a.size])
    end = float(a[i])
    return start, end, span


def to_clock(deg: float) -> float:
    """Degrees clockwise from 12 -> clock in 0.5 steps, 12 = top."""
    c = round((deg % 360.0) / 30.0 * 2) / 2
    return 12.0 if c == 0 or c == 12 else c


# ---------------------------------------------------------------- skeleton (R9)


def zhang_suen(mask: np.ndarray) -> np.ndarray:
    """Zhang-Suen thinning, vectorised. Input 0/1 array, returns 0/1 uint8 skeleton."""
    img = np.pad((mask > 0).astype(np.uint8), 1)
    while True:
        changed = False
        for step in (0, 1):
            c = img[1:-1, 1:-1]
            p2, p3, p4 = img[:-2, 1:-1], img[:-2, 2:], img[1:-1, 2:]
            p5, p6, p7 = img[2:, 2:], img[2:, 1:-1], img[2:, :-2]
            p8, p9 = img[1:-1, :-2], img[:-2, :-2]
            nb = [p2, p3, p4, p5, p6, p7, p8, p9]
            b = sum(n.astype(np.int16) for n in nb)
            seq = nb + [p2]
            a = sum(((seq[k] == 0) & (seq[k + 1] == 1)).astype(np.int16) for k in range(8))
            if step == 0:
                m = ((p2 & p4 & p6) == 0) & ((p4 & p6 & p8) == 0)
            else:
                m = ((p2 & p4 & p8) == 0) & ((p2 & p6 & p8) == 0)
            rem = (c == 1) & (b >= 2) & (b <= 6) & (a == 1) & m
            if rem.any():
                c[rem] = 0
                changed = True
        if not changed:
            return img[1:-1, 1:-1].copy()


def crossings(skel: np.ndarray) -> np.ndarray:
    """Crossing number per skeleton pixel: count of 0->1 steps around its 8 neighbours.

    1 = endpoint, 2 = line, >= 3 = junction. Unlike a plain neighbour count it is not fooled by
    staircase pixels of an 8-connected skeleton.
    """
    p = np.pad(skel.astype(np.uint8), 1)
    seq = [p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:], p[2:, 2:], p[2:, 1:-1], p[2:, :-2], p[1:-1, :-2], p[:-2, :-2]]
    seq.append(seq[0])
    a = sum(((seq[k] == 0) & (seq[k + 1] == 1)).astype(np.int16) for k in range(8))
    return a * (skel > 0)


_K3 = np.ones((3, 3), np.uint8)


def prune_spurs(skel: np.ndarray, min_len: int) -> np.ndarray:
    """Remove side branches shorter than min_len: erode endpoints min_len times, then regrow
    only from the surviving endpoints inside the original skeleton (restores the main ends)."""
    orig = skel.astype(np.uint8)
    pruned = orig.copy()
    for _ in range(min_len):
        ends = crossings(pruned) == 1
        if not ends.any():
            break
        pruned[ends] = 0
    if not pruned.any():
        return orig
    seeds = (crossings(pruned) == 1).astype(np.uint8)
    regrown = np.zeros_like(orig)
    for _ in range(min_len):
        seeds = cv2.dilate(seeds, _K3) & orig & (1 - pruned) & (1 - regrown)
        if not seeds.any():
            break
        regrown |= seeds
    return pruned | regrown


def skeleton_stats(skel: np.ndarray) -> tuple[float, int, int]:
    """(length_px with diagonal steps = sqrt2, endpoints, branch-point clusters)."""
    s = skel.astype(bool)
    orth = int((s[:, 1:] & s[:, :-1]).sum() + (s[1:, :] & s[:-1, :]).sum())
    diag = int((s[1:, 1:] & s[:-1, :-1]).sum() + (s[1:, :-1] & s[:-1, 1:]).sum())
    length = orth + math.sqrt(2) * diag
    if s.sum() == 1:
        length = 1.0
    cn = crossings(skel)
    endpoints = int((cn == 1).sum())
    branch = (cn >= 3).astype(np.uint8)
    n_branch = cv2.connectedComponents(branch, connectivity=8)[0] - 1 if branch.any() else 0
    return length, endpoints, n_branch


def image_orientation(ys: np.ndarray, xs: np.ndarray, tol_deg: float) -> str:
    if ys.size < 2:
        return "diagonal"
    cov = np.cov(np.vstack([xs, ys]).astype(float))
    vals, vecs = np.linalg.eigh(cov)
    vx, vy = vecs[:, int(np.argmax(vals))]
    ang = abs(math.degrees(math.atan2(vy, vx))) % 180
    ang = min(ang, 180 - ang)  # 0 = horizontal, 90 = vertical
    if ang <= tol_deg:
        return "horizontal"
    if ang >= 90 - tol_deg:
        return "vertical"
    return "diagonal"


# ---------------------------------------------------------------- one observation


def measure(mask: np.ndarray, view: ViewType, center_xy, image_size: tuple[int, int],
            diameter_mm: float | None, cfg: dict, center_note: str | None = None) -> Geometry:
    g = cfg["geometry"]
    w_img, h_img = image_size
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = np.pad(mask[y0:y1, x0:x1].astype(np.uint8), 2)

    skel = prune_spurs(zhang_suen(crop), g["min_branch_px"])
    length_px, endpoints, n_branch = skeleton_stats(skel)
    dt = cv2.distanceTransform(crop, cv2.DIST_L2, 3)
    sk_vals = dt[skel > 0] if skel.any() else dt[crop > 0]
    sy, sx = np.nonzero(skel)
    geo = Geometry(
        length_px=round(length_px, 1),
        length_rel=round(length_px / math.hypot(w_img, h_img), 4),
        # 2 * distance - 1: distance is measured from the pixel centre (a 1-px line -> width 1)
        width_px_median=round(max(1.0, float(np.median(sk_vals)) * 2 - 1), 2),
        width_px_max=round(max(1.0, float(sk_vals.max()) * 2 - 1), 2),
        arms=endpoints,
        branch_points=n_branch,
        image_orientation=image_orientation(sy, sx, g["image_orient_tol_deg"]),
    )

    if view == ViewType.TUNNEL and center_xy is not None:
        cx, cy = center_xy
        start, end, span = arc_of_angles(pixel_angles(ys, xs, cx, cy))
        r = np.hypot(xs - cx, ys - cy)
        r_mean = float(r.mean())
        geo.span_deg = round(span, 1)
        geo.clock = to_clock(start + span / 2)
        geo.clock_from, geo.clock_to = to_clock(start), to_clock(end)
        arc_ext = math.radians(span) * r_mean
        rad_ext = float(np.percentile(r, 95) - np.percentile(r, 5))
        geo.arc_extent_px, geo.radial_extent_px = round(arc_ext, 1), round(rad_ext, 1)
        ratio = arc_ext / rad_ext if rad_ext > 0 else math.inf
        if ratio >= g["orient_circ_ratio"]:
            geo.orientation = "circumferential"
        elif ratio <= g["orient_long_ratio"]:
            geo.orientation = "longitudinal"
        else:
            geo.orientation = "mixed"
        geo.width_rel = round(geo.width_px_max / r_mean, 4) if r_mean > 0 else 0.0
        if diameter_mm is None:
            geo.length_mm_note = "no diameter given"
        elif geo.orientation == "longitudinal":
            geo.length_mm_note = "longitudinal length needs several frames (run mode)"
        else:
            geo.length_mm = round(math.radians(span) * diameter_mm / 2, 1)
            geo.length_mm_note = f"circumferential length from span and {diameter_mm:g} mm diameter"
    else:
        why = "close-up view" if view == ViewType.CLOSE_UP else (center_note or "pipe center not found")
        geo.clock_note = f"not available ({why})"
        geo.orientation_note = f"not available ({why})"
        geo.length_mm_note = why
        geo.width_rel = round(geo.width_px_max / min(w_img, h_img), 4)
    return geo


def cluster_sizes(masks: list[np.ndarray], image_size: tuple[int, int], cfg: dict) -> list[int]:
    """For each mask: number of masks (incl. itself) within cluster_gap_rel of the short side."""
    if len(masks) <= 1:
        return [1] * len(masks)
    gap = max(1, int(round(cfg["geometry"]["cluster_gap_rel"] * min(image_size))))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * gap + 1, 2 * gap + 1))
    grown = [cv2.dilate(m.astype(np.uint8), kernel).astype(bool) for m in masks]
    return [sum(1 for j, m in enumerate(masks) if j == i or (grown[i] & m.astype(bool)).any())
            for i in range(len(masks))]

"""COCO segmentation -> binary mask."""

from __future__ import annotations

import cv2
import numpy as np


class MaskError(ValueError):
    pass


def decode(segmentation, height: int, width: int, warnings: list[str] | None = None,
           where: str = "") -> np.ndarray:
    """Polygons (list of flat [x, y, ...]) or uncompressed RLE -> uint8 mask (0/1)."""
    mask = np.zeros((height, width), np.uint8)
    if isinstance(segmentation, dict):
        counts = segmentation.get("counts")
        if isinstance(counts, str):
            raise MaskError(f"{where}: compressed RLE is not supported; please export polygons")
        h, w = segmentation.get("size", [height, width])
        flat = np.zeros(h * w, np.uint8)
        pos, val = 0, 0
        for c in counts:
            flat[pos:pos + c] = val
            pos += c
            val = 1 - val
        rle = flat.reshape((w, h)).T  # COCO RLE is column-major
        mask[: min(h, height), : min(w, width)] = rle[:height, :width]
        return mask
    for poly in segmentation or []:
        if len(poly) < 6:
            if warnings is not None:
                warnings.append(f"{where}: polygon with < 3 points skipped")
            continue
        pts = np.round(np.array(poly, float).reshape(-1, 2)).astype(np.int32)
        cv2.fillPoly(mask, [pts], 1)
        cv2.polylines(mask, [pts], True, 1, 1)  # keep 1-px wide outlines
    return mask

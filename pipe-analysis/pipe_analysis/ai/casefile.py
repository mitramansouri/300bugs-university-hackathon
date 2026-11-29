"""Case file for one AI request (research R7, data-model.md CaseFile).

Images (PNG, <= image_max_px): the annotated best frame, an unannotated crop around the mask bbox,
and up to `neighbour_frames` other observation frames. Facts: what the rules measured and decided.
The key is a sha256 over everything the answer depends on (research R5).
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from pipe_analysis.io_output import LIMITATIONS, _clean, coarse_limitations
from pipe_analysis.models import Defect, Frame

THRESHOLD_NOTE = "team assumption, not a standard"


class NoImage(Exception):
    pass


@dataclass
class CaseImage:
    role: str  # annotated_best | crop | neighbour | frame
    path: str
    png: bytes = field(repr=False)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.png).hexdigest()


@dataclass
class CaseFile:
    key: str
    request_type: str
    ref: str  # defect id or frame id
    images: list[CaseImage]
    facts: dict
    prompt_version: str

    def content_blocks(self, question: str) -> list[dict]:
        """Message content: each image with a short caption, then the facts and the question."""
        blocks: list[dict] = []
        for i, im in enumerate(self.images, 1):
            blocks.append({"type": "text", "text": f"Image {i}: {CAPTIONS.get(im.role, im.role)}"})
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                       "data": base64.standard_b64encode(im.png).decode()}})
        blocks.append({"type": "text", "text": "Facts from the rule-based analysis (JSON):\n"
                       + json.dumps(self.facts, indent=1, ensure_ascii=False, sort_keys=True)})
        blocks.append({"type": "text", "text": question})
        return blocks

    def record(self) -> dict:
        return {"key": self.key, "request_type": self.request_type, "ref": self.ref,
                "images": [{"role": im.role, "path": im.path, "sha256": im.sha256} for im in self.images],
                "facts": self.facts, "prompt_version": self.prompt_version}


CAPTIONS = {
    "annotated_best": "best frame, annotated by the rule engine (outline in status colour, green cross = "
                      "detected pipe centre if any, reasons in the footer)",
    "crop": "unannotated close crop around the detected mask",
    "neighbour": "another frame where the same defect was observed (unannotated)",
    "frame": "full frame (unannotated)",
}


# ---------------------------------------------------------------- images


def _png(img: np.ndarray, max_px: int) -> bytes:
    h, w = img.shape[:2]
    s = max_px / max(h, w)
    if s < 1:
        img = cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise NoImage("could not encode image")
    return buf.tobytes()


def _read(path: str | Path | None) -> np.ndarray | None:
    if not path or not Path(path).is_file():
        return None
    return cv2.imread(str(path))


def crop_image(img: np.ndarray, bbox: list[int], margin: float) -> np.ndarray:
    x, y, w, h = bbox
    mx, my = int(w * margin) + 8, int(h * margin) + 8
    H, W = img.shape[:2]
    return img[max(0, y - my):min(H, y + h + my), max(0, x - mx):min(W, x + w + mx)]


def crop_png(d: Defect, frame: Frame, cfg: dict) -> bytes | None:
    img = _read(frame.image_path)
    if img is None or d.best_obs is None:
        return None
    return _png(crop_image(img, d.best_obs.bbox_px, cfg["ai"]["crop_margin"]), cfg["ai"]["image_max_px"])


def _neighbours(d: Defect, n: int) -> list[str]:
    ids = []
    for oid in d.observation_ids:
        fid = oid.rsplit("#", 1)[0]
        if fid != d.best_frame and fid not in ids:
            ids.append(fid)
    if len(ids) <= n:
        return ids
    step = len(ids) / n  # evenly spread over the defect's track
    return [ids[int(i * step)] for i in range(n)]


# ---------------------------------------------------------------- facts


def defect_facts(d: Defect, frame: Frame, cfg: dict) -> dict:
    g = asdict(d.geometry)
    return _clean({
        "defect_id": d.defect_id, "class_name": d.class_name, "view": d.view,
        "distance_m": d.distance_m, "distance_note": d.distance_note,
        "rule_status": d.status, "rule_reason": d.reason,
        "fired_rules": [{"rule_id": fr.rule_id, "level": fr.level, "value": fr.value,
                         "threshold": fr.threshold, "threshold_note": THRESHOLD_NOTE if fr.threshold is not None else None,
                         "text": fr.text} for fr in d.fired_rules],
        "measurements": {k: g[k] for k in ("clock", "clock_from", "clock_to", "span_deg", "orientation",
                                            "length_rel", "length_mm", "width_rel", "width_approximate",
                                            "arms", "cluster_size", "image_orientation")},
        "frame_quality": {"best_frame": d.best_frame, "quality": frame.quality,
                          "quality_reason": frame.quality_reason},
        "center_note": d.center_note,
        "change": asdict(d.change) if d.change else None,
        "observations": d.observation_count,
        "limitations": LIMITATIONS + coarse_limitations(cfg["rules"]),
    })


def case_key(request_type: str, ai_cfg: dict, effort: str, facts: dict, image_hashes: list[str],
             model: str | None = None) -> str:
    blob = json.dumps({"request_type": request_type, "prompt_version": ai_cfg["prompt_version"],
                       "model": model or ai_cfg["model"], "effort": effort, "facts": facts,
                       "images": image_hashes}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


def build_defect_case(d: Defect, frames: dict[str, Frame], out_dir: str | Path, cfg: dict,
                      model: str | None = None) -> CaseFile:
    """Build, persist (ai/casefiles/<key>.json) and return the opinion case file. Raises NoImage."""
    ai = cfg["ai"]
    frame = frames[d.best_frame]
    original = _read(frame.image_path)
    if original is None:
        raise NoImage(f"frame image {d.best_frame} not available")
    if d.best_obs is None:
        raise NoImage("mask position not in defects.json (re-run analyze to get best_bbox_px)")
    images = []
    annotated = _read(Path(out_dir) / d.annotated_image) if d.annotated_image else None
    images.append(CaseImage("annotated_best", d.annotated_image or "", _png(annotated, ai["image_max_px"]))
                  if annotated is not None else CaseImage("frame", d.best_frame, _png(original, ai["image_max_px"])))
    images.append(CaseImage("crop", d.best_frame, _png(crop_image(original, d.best_obs.bbox_px, ai["crop_margin"]),
                                                       ai["image_max_px"])))
    for fid in _neighbours(d, int(ai["neighbour_frames"])):
        img = _read(frames[fid].image_path) if fid in frames else None
        if img is not None:
            images.append(CaseImage("neighbour", fid, _png(img, ai["image_max_px"])))
    facts = defect_facts(d, frame, cfg)
    key = case_key("opinion", ai, ai["effort_opinion"], facts, [im.sha256 for im in images], model)
    cf = CaseFile(key, "opinion", d.defect_id, images, facts, ai["prompt_version"])
    path = Path(out_dir) / "ai" / "casefiles" / f"{key}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cf.record(), indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return cf

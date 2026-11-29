"""Load coco.json (+ optional run.json, previous defects.json), validate, join by file_name."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from pipe_analysis.models import Frame, Mode


class InputError(Exception):
    """Invalid input; `problems` are lines '<file>: <json path>: <message>' (CLI exit 2)."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


class PreviousMismatch(Exception):
    """--previous belongs to another pipe or schema (CLI exit 3)."""


@dataclass
class InputData:
    mode: Mode
    run_meta: dict
    frames: list[Frame]
    anns_by_image: dict[int, list[dict]]
    categories: dict[int, str]
    run_label: str
    warnings: list[str] = field(default_factory=list)


def _load_json(path: Path, problems: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(f"{path.name}: file not found ({path})")
    except json.JSONDecodeError as e:
        problems.append(f"{path.name}: not valid JSON ({e})")
    return None


def _require(obj: dict, keys: list[str], fname: str, where: str, problems: list[str]) -> bool:
    ok = True
    for k in keys:
        if k not in obj:
            problems.append(f"{fname}: {where}.{k}: required field missing")
            ok = False
    return ok


def load_inputs(coco_path, images_dir, run_path=None) -> InputData:
    coco_path, images_dir = Path(coco_path), Path(images_dir)
    problems: list[str] = []
    coco = _load_json(coco_path, problems)
    run = _load_json(Path(run_path), problems) if run_path else None
    if problems:
        raise InputError(problems)
    cf = coco_path.name
    for key in ("images", "annotations", "categories"):
        if not isinstance(coco.get(key), list):
            problems.append(f"{cf}: {key}: required list missing")
    if problems:
        raise InputError(problems)
    if not coco["images"]:
        problems.append(f"{cf}: images: empty, nothing to analyse")

    categories = {}
    for i, c in enumerate(coco["categories"]):
        if _require(c, ["id", "name"], cf, f"categories[{i}]", problems):
            categories[c["id"]] = str(c["name"])

    run_frames: dict[str, dict] = {}
    if run is not None:
        rf = Path(run_path).name
        _require(run, ["pipe_id", "frames"], rf, "$", problems)
        for i, fr in enumerate(run.get("frames") or []):
            if not _require(fr, ["file_name"], rf, f"frames[{i}]", problems):
                continue
            d = fr.get("distance_m")
            if d is not None and (not isinstance(d, (int, float)) or d < 0):
                problems.append(f"{rf}: frames[{i}].distance_m: must be ≥ 0, got {d}")
            if fr["file_name"] in run_frames:
                problems.append(f"{rf}: frames[{i}].file_name: duplicate '{fr['file_name']}'")
            run_frames[fr["file_name"]] = fr

    frames: list[Frame] = []
    seen_ids = set()
    for i, im in enumerate(coco["images"]):
        if not _require(im, ["id", "file_name", "width", "height"], cf, f"images[{i}]", problems):
            continue
        seen_ids.add(im["id"])
        meta = im  # fallback: metadata directly on COCO images
        if run is not None:
            if im["file_name"] not in run_frames:
                problems.append(f"{Path(run_path).name}: frames: no entry for COCO image '{im['file_name']}'")
                continue
            meta = run_frames[im["file_name"]]
        img_path = images_dir / im["file_name"]
        frames.append(Frame(
            frame_id=im["file_name"], image_id=im["id"],
            image_path=str(img_path) if img_path.is_file() else None,
            width=int(im["width"]), height=int(im["height"]),
            timestamp_s=meta.get("timestamp_s"), distance_m=meta.get("distance_m"),
            distance_source=meta.get("distance_source"), view_input=meta.get("view"),
        ))

    anns: dict[int, list[dict]] = {}
    for i, a in enumerate(coco["annotations"]):
        if not _require(a, ["id", "image_id", "category_id", "segmentation"], cf, f"annotations[{i}]", problems):
            continue
        if a["image_id"] not in seen_ids:
            problems.append(f"{cf}: annotations[{i}].image_id: unknown image id {a['image_id']}")
            continue
        if a["category_id"] not in categories:
            problems.append(f"{cf}: annotations[{i}].category_id: unknown category {a['category_id']}")
            continue
        seg = a["segmentation"]
        if isinstance(seg, dict) and isinstance(seg.get("counts"), str):
            problems.append(f"{cf}: annotations[{i}].segmentation: compressed RLE is not supported; "
                            "please export polygons")
            continue
        anns.setdefault(a["image_id"], []).append(a)
    if problems:
        raise InputError(problems)

    mode = Mode.RUN if run is not None else Mode.STILL_IMAGES
    meta = run or {}
    if mode == Mode.RUN:
        frames.sort(key=lambda f: (f.distance_m is None, f.distance_m or 0.0, f.frame_id))
    run_label = str(meta.get("run_label") or coco_path.stem)
    missing = [f.frame_id for f in frames if f.image_path is None]
    warnings = [f"{len(missing)} image file(s) not found in {images_dir}"] if missing else []
    return InputData(mode, meta, frames, anns, categories, run_label, warnings)


def read_gray(path: str | None) -> np.ndarray | None:
    if not path:
        return None
    return cv2.imread(path, cv2.IMREAD_GRAYSCALE)


def load_previous(path, pipe_id: str) -> dict:
    path = Path(path)
    problems: list[str] = []
    prev = _load_json(path, problems)
    if problems:
        raise InputError(problems)
    if str(prev.get("schema_version", "")).split(".")[0] != "1":
        raise PreviousMismatch(f"{path.name}: schema_version {prev.get('schema_version')} is not 1.x")
    prev_pipe = (prev.get("pipe") or {}).get("pipe_id")
    if prev_pipe != pipe_id:
        raise PreviousMismatch(f"{path.name}: previous run is for pipe '{prev_pipe}', this run is '{pipe_id}'")
    return prev

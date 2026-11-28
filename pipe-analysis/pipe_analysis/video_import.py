"""Input adapter: video + SAM video annotations -> frames/ + coco.json (+ run.json).

The segmentation teammate exports SAM 3.x video tracking as one JSON:
  {fps, width, height, bbox_format: "xyxy_inclusive", total_frames,
   frames: [{frame_index, timestamp_seconds, objects: [{object_id, label, score, bbox, segmentation}]}]}
where `segmentation` is a list of polygons, each a list of [x, y] points.

This writes the module's own input contract (specs/001-defect-analysis/contracts/): PNG frames, a COCO
file with polygon annotations, and, when `length_m` is given, a run.json whose distances assume a
uniform camera speed over that length (clearly marked as an assumption, not a measurement).
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2


class VideoImportError(ValueError):
    pass


def _polygons(seg) -> list[list[float]]:
    """SAM [[[x, y], ...], ...] -> COCO [[x1, y1, x2, y2, ...], ...] (polygons with >= 3 points)."""
    out = []
    for poly in seg or []:
        if poly and isinstance(poly[0], (int, float)):  # already flat
            flat = [float(v) for v in poly]
        else:
            flat = [float(v) for pt in poly for v in pt[:2]]
        if len(flat) >= 6:
            out.append(flat)
    return out


def import_sam_video(video: str | Path, annotations: str | Path, out_dir: str | Path, every: int = 3,
                     length_m: float | None = None, pipe_id: str | None = None, run_label: str = "video",
                     diameter_mm: float | None = None) -> dict:
    """Write out_dir/frames/*.png, out_dir/coco.json and (with length_m) out_dir/run.json.

    Frames kept: every `every`-th video frame (run mode: all of them, so coverage sees the empty pipe
    too; still-images mode: only those with detections). Returns a short report dict."""
    video, annotations, out_dir = Path(video), Path(annotations), Path(out_dir)
    if every < 1:
        raise VideoImportError("--every must be >= 1")
    try:
        ann = json.loads(annotations.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise VideoImportError(f"{annotations}: cannot read annotations ({e})") from e
    for k in ("frames", "width", "height"):
        if k not in ann:
            raise VideoImportError(f"{annotations.name}: '{k}' missing — not a SAM video export?")
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise VideoImportError(f"{video}: cannot open video")
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    n_video = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(ann.get("fps") or cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if (W, H) != (ann["width"], ann["height"]):
        raise VideoImportError(f"video is {W}x{H} but annotations say {ann['width']}x{ann['height']}")

    by_index = {fr["frame_index"]: fr for fr in ann["frames"]}
    n = max(n_video, int(ann.get("total_frames") or 0), max(by_index, default=-1) + 1)
    duration = (n - 1) / fps if n > 1 else 1.0
    run_mode = length_m is not None
    keep = [i for i in range(0, n, every) if run_mode or (by_index.get(i) or {}).get("objects")]
    if not keep:
        raise VideoImportError("no frames with detections to import")

    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    labels = sorted({o.get("label", "crack") for fr in ann["frames"] for o in fr.get("objects", [])}) or ["crack"]
    cat_id = {name: i + 1 for i, name in enumerate(labels)}
    images, anns, run_frames = [], [], []
    keep_set, idx, ann_id = set(keep), 0, 0
    while idx < n:
        ok, img = cap.read()
        if not ok:
            break
        if idx in keep_set:
            name = f"frame_{idx:05d}.png"
            cv2.imwrite(str(frames_dir / name), img)
            image_id = len(images) + 1
            fr = by_index.get(idx) or {}
            t = float(fr.get("timestamp_seconds", idx / fps))
            images.append({"id": image_id, "file_name": name, "width": W, "height": H})
            for o in fr.get("objects", []):
                polys = _polygons(o.get("segmentation"))
                if not polys:
                    continue
                ann_id += 1
                x0, y0, x1, y1 = o["bbox"]
                anns.append({"id": ann_id, "image_id": image_id, "category_id": cat_id[o.get("label", "crack")],
                             "segmentation": polys, "bbox": [x0, y0, x1 - x0 + 1, y1 - y0 + 1],
                             "area": float((x1 - x0 + 1) * (y1 - y0 + 1)), "iscrowd": 0,
                             "score": o.get("score"), "track_id": o.get("object_id")})
            if run_mode:
                run_frames.append({"file_name": name, "timestamp_s": round(t, 3),
                                   "distance_m": round(length_m * t / duration, 3),
                                   "distance_source": f"assumed: uniform speed, {length_m:g} m over the "
                                                      f"{duration:.1f} s video (not measured)"})
        idx += 1
    cap.release()
    if len(images) < len(keep):
        raise VideoImportError(f"video ended early: read {idx} frames, expected {n}")

    coco = {"info": {"description": f"imported from {video.name} + {annotations.name}",
                     "model": ann.get("model"), "prompt": ann.get("prompt"), "source_video": ann.get("video")},
            "images": images, "annotations": anns,
            "categories": [{"id": i, "name": name} for name, i in cat_id.items()]}
    (out_dir / "coco.json").write_text(json.dumps(coco))
    report = {"out": str(out_dir), "frames": len(images), "annotations": len(anns),
              "frames_with_detections": sum(1 for im in images if any(a["image_id"] == im["id"] for a in anns)),
              "tracks": len({a["track_id"] for a in anns}), "mode": "run" if run_mode else "still_images"}
    if run_mode:
        run = {"schema_version": "1.0", "pipe_id": pipe_id or video.stem, "run_label": run_label,
               "diameter_mm": diameter_mm, "pipe_length_m": length_m,
               "source": f"{ann.get('model', 'SAM')} video import of {ann.get('video') or video.name}; distances "
                         f"assume uniform speed over {length_m:g} m",
               "frames": run_frames}
        (out_dir / "run.json").write_text(json.dumps(run, indent=1))
    return report

"""Orchestrates path A (process an upload) and path B (import Colab results). Both produce the
same inspection.json v2 (constitution Principle IV) and both are rated by the pipe_analysis engine
through app/pipeline/analysis.py (Principle VIII, feature 009)."""
from __future__ import annotations

import bisect
import logging
import shutil
from pathlib import Path

import cv2
import numpy as np

from .. import config, model_loader, storage
from .analysis import AnalysisRecorder, rate
from .assemble import build_inspection, clear_frames
from .geometry import route_length
from .route import parse_route_csv
from .run_model import detect_video, read_scores, write_scores
from .video_io import make_even, reencode

log = logging.getLogger("pipescout.process")

NO_OVERLAY_WARNING = "No crack outline was found in the processed video."


def _find_input(folder: Path, stem: str) -> Path:
    matches = sorted((folder / "input").glob(f"{stem}.*"))
    if not matches:
        raise FileNotFoundError(f"Missing uploaded file: {stem}")
    return matches[0]


def _stage(insp_id: str, lo: float, hi: float, stage: str):
    """Progress callback `cb(frac, text=None)` that writes status.json only when progress moved by at
    least 1 % or the stage text changed (e.g. SAM 3.1 stages, specs/010-sam3-model research R5)."""
    last: list = [-1.0, None]

    def cb(frac: float, text: str | None = None) -> None:
        p = lo + (hi - lo) * frac
        label = text or stage
        if p - last[0] >= 0.01 or frac >= 1.0 or label != last[1]:
            last[0], last[1] = max(p, last[0]), label
            storage.write_status(insp_id, "processing", last[0], label)

    cb(0.0)
    return cb


def _fresh_recorder(folder: Path) -> AnalysisRecorder:
    shutil.rmtree(folder / "analysis", ignore_errors=True)
    clear_frames(folder)
    return AnalysisRecorder(folder)


def process_upload(
    insp_id: str,
    speed_mps: float,
    model=None,
    assume_route: bool = False,
    assume_speed: bool = False,
) -> dict:
    folder = storage.inspection_dir(insp_id)
    meta = storage.read_meta(insp_id)
    _stage(insp_id, 0.0, 0.02, "reading video")
    model = model or model_loader.get_model()
    recorder = _fresh_recorder(folder)

    info = detect_video(_find_input(folder, "video"), folder, model, _stage(insp_id, 0.02, 0.85, "detecting cracks"),
                        recorder=recorder)
    model_loader.record_ms_per_frame(info["msPerFrame"])

    warnings = []
    route_path = folder / "input" / "route.csv"
    if route_path.exists():
        route = parse_route_csv(route_path.read_text(encoding="utf-8-sig"))
    else:
        distance = speed_mps * info["durationSec"]
        route = [(0.0, 0.0), (distance, 0.0)]
        route_path.write_text(f"x,y\n0,0\n{distance},0\n", encoding="utf-8")


    _stage(insp_id, 0.85, 0.97, "rating cracks")
    recorder.finish(insp_id, meta["createdAt"], speed_mps, route_length(route))
    engine = rate(recorder.dir, coarse_masks=False)

    _stage(insp_id, 0.97, 1.0, "locating cracks")
    data = build_inspection(
        insp_id=insp_id, folder=folder, created_at=meta["createdAt"], fps=info["fps"],
        duration_sec=info["durationSec"], speed_mps=speed_mps, route=route, engine=engine,
        source="processed", model_name=getattr(model, "name", "unknown"), extra_warnings=warnings,
    )
    storage.write_inspection(insp_id, data)
    storage.write_status(insp_id, "done", 1.0, "done")
    return data


def _small(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    s = min(1.0, config.ANALYSIS_MAX_SIDE / max(h, w))
    if s >= 1:
        return frame
    return cv2.resize(frame, (max(2, round(w * s)), max(2, round(h * s))), interpolation=cv2.INTER_AREA)


def overlay_mask(original: np.ndarray, processed: np.ndarray) -> np.ndarray:
    """research R4: pixels where the processed video differs clearly from the original (the overlay).
    Colour-agnostic; re-encoding differences stay below OVERLAY_DIFF_THRESHOLD."""
    if processed.shape != original.shape:
        processed = cv2.resize(processed, (original.shape[1], original.shape[0]), interpolation=cv2.INTER_AREA)
    diff = cv2.absdiff(original, processed).max(axis=2)
    m = (diff > config.OVERLAY_DIFF_THRESHOLD).astype(np.uint8)
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def record_overlay(orig_path: Path, proc_path: Path, rows: list[tuple[float, float, float]],
                   recorder: AnalysisRecorder, progress=None) -> bool:
    """Walks both videos in step at ANALYSIS_FPS and records frame + overlay mask + nearest score.
    Returns True when any analysed frame shows enough overlay pixels to count as a crack area."""
    a, b = cv2.VideoCapture(str(orig_path)), cv2.VideoCapture(str(proc_path))
    try:
        fps_a = a.get(cv2.CAP_PROP_FPS) or 30.0
        fps_b = b.get(cv2.CAP_PROP_FPS) or fps_a
        count = int(a.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        step = max(1, round(fps_a / config.ANALYSIS_FPS))
        times = [r[0] for r in rows]
        seen_overlay = False
        i = j = 0
        frame_b = None
        while True:
            ok, frame_a = a.read()
            if not ok:
                break
            if i % step == 0:
                t = i / fps_a
                want = int(round(t * fps_b))
                while j <= want:
                    ok_b, fb = b.read()
                    if not ok_b:
                        frame_b = None
                        break
                    frame_b, j = fb, j + 1
                if frame_b is None:
                    break  # processed video is shorter: the rest is not analysed (length warning covers it)
                small_a = _small(make_even(frame_a))
                mask = overlay_mask(small_a, _small(make_even(frame_b)))
                area = float(mask.mean())
                seen_overlay = seen_overlay or area >= config.AREA_THRESHOLD
                k = bisect.bisect_left(times, t)
                near = min((x for x in (k - 1, k) if 0 <= x < len(rows)), key=lambda x: abs(times[x] - t))
                recorder.add(t, small_a, mask.astype(np.float32), rows[near][1], area)
                if progress and count:
                    progress(min(1.0, i / count))
            i += 1
    finally:
        a.release()
        b.release()
    return seen_overlay


def process_import(insp_id: str, speed_mps: float) -> dict:
    folder = storage.inspection_dir(insp_id)
    meta = storage.read_meta(insp_id)
    route = parse_route_csv(_find_input(folder, "route").read_text(encoding="utf-8-sig"))
    rows = read_scores(_find_input(folder, "scores"))

    orig = reencode(_find_input(folder, "originalVideo"), folder / "original.mp4", _stage(insp_id, 0.0, 0.4, "encoding"))
    proc = reencode(_find_input(folder, "processedVideo"), folder / "processed.mp4", _stage(insp_id, 0.4, 0.8, "encoding"))
    write_scores(folder / "scores.csv", rows)

    warnings = []
    if abs(orig["durationSec"] - proc["durationSec"]) > 0.5:
        warnings.append(
            f"The original video ({orig['durationSec']:.1f} s) and the processed video ({proc['durationSec']:.1f} s) "
            "have different lengths; the two videos may not line up."
        )
    if rows[-1][0] > orig["durationSec"] + 1:
        warnings.append("The scores file goes beyond the end of the video; some cracks may be misplaced.")

    recorder = _fresh_recorder(folder)
    seen = record_overlay(folder / "original.mp4", folder / "processed.mp4", rows, recorder,
                          _stage(insp_id, 0.8, 0.9, "rating cracks"))
    if not seen:
        warnings.append(NO_OVERLAY_WARNING)
    _stage(insp_id, 0.9, 0.97, "rating cracks")
    recorder.finish(insp_id, meta["createdAt"], speed_mps, route_length(route))
    engine = rate(recorder.dir, coarse_masks=True)  # overlay outlines are drawings, not pixel masks

    _stage(insp_id, 0.97, 1.0, "locating cracks")
    data = build_inspection(
        insp_id=insp_id, folder=folder, created_at=meta["createdAt"], fps=orig["fps"],
        duration_sec=orig["durationSec"], speed_mps=speed_mps, route=route, engine=engine,
        source="imported", model_name="imported", extra_warnings=warnings,
    )
    storage.write_inspection(insp_id, data)
    storage.write_status(insp_id, "done", 1.0, "done")
    return data


def save_upload_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)

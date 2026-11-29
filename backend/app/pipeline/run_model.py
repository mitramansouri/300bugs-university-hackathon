"""Path A: run the detector on sampled frames and write both videos + scores.csv."""
from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .. import config
from .video_io import H264Writer, VideoError, make_even, open_video

OVERLAY_BGR = np.array([40, 40, 255], dtype=np.float32)


def downscale(frame: np.ndarray, max_side: int) -> np.ndarray:
    h, w = frame.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return frame
    return cv2.resize(frame, (max(2, int(w * scale)), max(2, int(h * scale))), interpolation=cv2.INTER_AREA)


def overlay(frame: np.ndarray, mask_full: np.ndarray | None) -> np.ndarray:
    if mask_full is None:
        return frame
    on = mask_full >= config.MASK_PIXEL_THRESHOLD
    if not on.any():
        return frame
    out = frame.astype(np.float32)
    out[on] = out[on] * 0.35 + OVERLAY_BGR * 0.65
    return out.astype(np.uint8)


def check_prediction(mask, score, shape) -> tuple[np.ndarray, float]:
    mask = np.asarray(mask, dtype=np.float32)
    if mask.shape != shape:
        raise ValueError(f"The detector returned a mask of shape {mask.shape}; expected {shape} (see 'Crack detector' in README.md).")
    # Non-finite values (NaN, inf) count as "no crack" so they can't poison areas or averages.
    mask = np.nan_to_num(mask, nan=0.0, posinf=0.0, neginf=0.0)
    score = float(score)
    if not np.isfinite(score):
        score = 0.0
    return np.clip(mask, 0.0, 1.0), float(min(1.0, max(0.0, score)))


VIDEO_MODEL_SHARE = 0.6  # share of the detect stage spent waiting for a whole-video model (research R5)
STAGE_PREPARING = "preparing the videos"


def detect_video(src: Path, out_dir: Path, model, progress: Callable[..., None] | None = None,
                 recorder=None) -> dict:
    """Writes original.mp4, processed.mp4 and scores.csv into out_dir
    (data-model.md FrameScore.timeSec, FrameScore.score, FrameScore.area). Every k-th sampled frame
    (k = MODEL_FPS / ANALYSIS_FPS) also goes to `recorder` (analysis.AnalysisRecorder, feature 009).

    A whole-video model (one with `predict_video`, e.g. SAM 3.1; specs/010-sam3-model/contracts/
    model-slot-video.md) runs once before the frame loop; its outlines then replace `predict` for the
    sampled frames and are drawn on every frame of the processed video. `progress(frac, text=None)`."""
    cap, fps, count = open_video(src)
    step = max(1, round(fps / config.MODEL_FPS))
    every = max(1, round(config.MODEL_FPS / config.ANALYSIS_FPS))
    orig = proc = None
    last_mask_full: np.ndarray | None = None
    rows: list[tuple[float, float, float]] = []
    model_ms = 0.0
    video_pred = None
    base, loop_text = 0.0, None
    if hasattr(model, "predict_video"):
        def report(frac: float, text: str) -> None:
            if progress:
                progress(VIDEO_MODEL_SHARE * min(1.0, max(0.0, frac)), text)

        try:
            video_pred = model.predict_video(src, out_dir / getattr(model, "work_dir_name", "model"), report)
        except Exception:
            cap.release()
            raise
        model_ms = video_pred.seconds * 1000
        base, loop_text = VIDEO_MODEL_SHARE, STAGE_PREPARING
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame = make_even(frame)
            h, w = frame.shape[:2]
            if orig is None:
                orig = H264Writer(out_dir / "original.mp4", w, h, fps)
                proc = H264Writer(out_dir / "processed.mp4", w, h, fps)
            if i % step == 0:
                small = downscale(frame, config.MODEL_MAX_SIDE)
                if video_pred is not None:
                    mask, score = video_pred.at(i, small.shape[:2])
                else:
                    t0 = time.perf_counter()
                    mask, score = model.predict(small)
                    model_ms += (time.perf_counter() - t0) * 1000
                mask, score = check_prediction(mask, score, small.shape[:2])
                area = float((mask >= config.MASK_PIXEL_THRESHOLD).mean())
                rows.append((i / fps, score, area))
                if video_pred is None:
                    last_mask_full = cv2.resize(mask, (w, h), interpolation=cv2.INTER_LINEAR)
                if recorder is not None and (len(rows) - 1) % every == 0:
                    objects = None
                    if video_pred is not None and getattr(video_pred, "has_tracks", False):
                        # feature 012: one outline per tracked object, with the start of its run;
                        # runs bridge holes shorter than the analysis sampling interval (research R4).
                        objects = [(oid, m, s, video_pred.run_start_sec(oid, i, step * every))
                                   for oid, m, s in video_pred.objects_at(i, small.shape[:2])]
                    recorder.add(i / fps, frame, mask, score, area, objects=objects)
            if video_pred is not None:  # its own outline on every frame (spec FR-005a)
                last_mask_full = video_pred.at(i, (h, w))[0]
            orig.write(frame)
            proc.write(overlay(frame, last_mask_full))
            i += 1
            if progress and count and i % 10 == 0:
                frac = base + (1.0 - base) * min(1.0, i / count)
                if loop_text:
                    progress(frac, loop_text)
                else:  # one-argument callbacks (older callers) keep working
                    progress(frac)
    finally:
        cap.release()
        for wtr in (orig, proc):
            if wtr:
                wtr.close()
    if i == 0:
        raise VideoError("The video has no readable frames.")
    write_scores(out_dir / "scores.csv", rows)
    return {
        "fps": fps,
        "frames": i,
        "durationSec": i / fps,
        "msPerFrame": model_ms / max(1, len(rows)),
        "rows": rows,
    }


def write_scores(path: Path, rows: list[tuple[float, float, float]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["timeSec", "score", "area"])
        for t, s, a in rows:
            wr.writerow([f"{t:.3f}", f"{s:.4f}", f"{a:.6f}"])


def read_scores(path: Path) -> list[tuple[float, float, float]]:
    """Reads and validates a scores CSV (used for imports, path B)."""
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.reader(text.splitlines())
    rows = list(reader)
    if not rows:
        raise ValueError("The scores file is empty.")
    header = [h.strip() for h in rows[0]]
    try:
        ti, si, ai = header.index("timeSec"), header.index("score"), header.index("area")
    except ValueError:
        raise ValueError("Scores line 1: the header must contain timeSec, score and area.") from None
    out: list[tuple[float, float, float]] = []
    last_t = -1.0
    for n, row in enumerate(rows[1:], start=2):
        if not row or all(not c.strip() for c in row):
            continue
        try:
            t, s, a = float(row[ti]), float(row[si]), float(row[ai])
        except (IndexError, ValueError):
            raise ValueError(f"Scores line {n}: timeSec, score and area must be numbers.") from None
        if not (0 <= s <= 1 and 0 <= a <= 1):
            raise ValueError(f"Scores line {n}: score and area must be between 0 and 1.")
        if t < last_t:
            raise ValueError(f"Scores line {n}: timeSec must not go backwards.")
        last_t = t
        out.append((t, s, a))
    if not out:
        raise ValueError("The scores file has no rows.")
    return out

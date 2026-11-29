"""Video reading and browser-playable H.264 writing (research R1)."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Iterator

import cv2
import imageio_ffmpeg
import numpy as np


class VideoError(ValueError):
    """Plain-language video problem shown to the user."""


def open_video(path: Path) -> tuple[cv2.VideoCapture, float, int]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoError("The video file could not be opened. Try an MP4, MOV, AVI or MKV file.")
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or math.isnan(fps) or fps <= 0 or fps > 240:
        fps = 25.0
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    return cap, float(fps), max(count, 0)


def iter_frames(path: Path) -> Iterator[np.ndarray]:
    cap, _, _ = open_video(path)
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            yield frame
    finally:
        cap.release()


def make_even(frame: np.ndarray) -> np.ndarray:
    """yuv420p needs even width and height."""
    h, w = frame.shape[:2]
    return frame[: h - (h % 2), : w - (w % 2)]


class H264Writer:
    """Pipes BGR frames into the bundled ffmpeg: libx264, yuv420p, +faststart, 1 s keyframes."""

    def __init__(self, path: Path, width: int, height: int, fps: float) -> None:
        self.path = path
        self.frames = 0
        self._gen = imageio_ffmpeg.write_frames(
            str(path),
            (width, height),
            fps=fps,
            codec="libx264",
            pix_fmt_in="rgb24",
            pix_fmt_out="yuv420p",
            macro_block_size=2,
            quality=None,
            output_params=["-preset", "veryfast", "-crf", "23", "-g", str(max(1, round(fps))), "-movflags", "+faststart"],
            ffmpeg_log_level="error",
        )
        self._gen.send(None)

    def write(self, frame_bgr: np.ndarray) -> None:
        self._gen.send(np.ascontiguousarray(frame_bgr[:, :, ::-1]))
        self.frames += 1

    def close(self) -> None:
        self._gen.close()


def reencode(src: Path, dst: Path, progress=None) -> dict:
    """Re-encode any readable video to browser-playable H.264 with the same fps."""
    cap, fps, count = open_video(src)
    writer = None
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame = make_even(frame)
            if writer is None:
                writer = H264Writer(dst, frame.shape[1], frame.shape[0], fps)
            writer.write(frame)
            if progress and count and writer.frames % 15 == 0:
                progress(min(1.0, writer.frames / count))
    finally:
        cap.release()
        if writer:
            writer.close()
    if writer is None or writer.frames == 0:
        raise VideoError("The video has no readable frames.")
    return {"fps": fps, "frames": writer.frames, "durationSec": writer.frames / fps}


def read_frame_at(path: Path, time_sec: float, fps: float) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(path))
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(time_sec * fps))))
        ok, frame = cap.read()
        return frame if ok else None
    finally:
        cap.release()

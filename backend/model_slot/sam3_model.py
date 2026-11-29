"""SAM 3.1 (Meta, cloud) behind the model slot (feature 010; specs/010-sam3-model/contracts/model-slot-video.md).

The owner's script backend/model_slot/sam3/sam3_api.py is run UNCHANGED as a child process, once per
video (constitution IV). It uploads the whole video to Meta's API and writes annotations.json with
per-frame crack outlines; this module turns those outlines back into the masks and scores every
PipeScout model returns.

Secrets (constitution VII): the Meta API key is handed to the child only through its environment,
never on its command line, and is replaced by *** in everything that is saved or logged.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

log = logging.getLogger("pipescout.sam3")

NAME = "SAM 3.1"
NO_SCORE = 0.5  # outline without any confidence: counts, but always "needs expert review" (< 0.6)
REQUIRED_PACKAGES = {"openai": "openai", "meta_sam_parser": "meta-sam-parser", "tqdm": "tqdm",
                     "imageio_ffmpeg": "imageio-ffmpeg"}
CLIP_FRAMES, CLIP_FPS = 5, 5  # "Test model": a 1-second clip of the test frame (research R7)

# Progress stages (data-model.md "Progress stages") and their share of the SAM 3.1 run (research R5).
STAGE_SENDING = "sending video to SAM 3.1"
STAGE_FINDING = "SAM 3.1 is finding cracks"
STAGE_READING = "reading SAM 3.1 results"
FINDING_AT = 0.10

# Plain messages (data-model.md Sam3Failure).
LOG_HINT = " Details are in sam3/sam3_log.txt in the inspection folder."
MSG_NO_KEY = "No Meta API key: add META_API_KEY to backend/.env and restart the backend."
MSG_NO_SCRIPT = "The SAM 3.1 script is missing: backend/model_slot/sam3/sam3_api.py."
MSG_AUTH = "SAM 3.1 rejected the Meta API key. Check META_API_KEY in backend/.env."
MSG_CONNECTION = "SAM 3.1 could not be reached. Check the internet connection and try again."
MSG_TIMEOUT = "SAM 3.1 took too long to answer. Try a shorter video."
MSG_BUSY = "SAM 3.1 is busy (too many requests). Wait a minute and try again."
MSG_UNREADABLE = ("SAM 3.1's answer could not be read. Its raw answer is kept in the inspection folder "
                  "(sam3/raw_api_output.txt).")
MSG_UNFINISHED = "SAM 3.1 stopped before finishing its answer. Please try again."
MSG_SERVICE = "SAM 3.1 reported an error while working on the video." + LOG_HINT

_AUTH = {"AuthenticationError", "PermissionDeniedError"}
_CONNECTION = {"APIConnectionError"}
_TIMEOUT = {"APITimeoutError", "Timeout", "ReadTimeout"}
_BUSY = {"RateLimitError"}
_UNREADABLE = {"KeyError", "ValueError", "IndexError", "InvalidSegmentationMaskError", "JSONDecodeError"}
_EXC_LINE = re.compile(r"^([A-Za-z_][\w.]*)(?::\s?(.*))?$")
_PERCENT = re.compile(r"(\d{1,3})%\|")


class Sam3Error(RuntimeError):
    """A SAM 3.1 failure with a plain, secret-free message (shown to the user as is)."""

    plain = True


def missing_packages() -> list[str]:
    return [pip for mod, pip in REQUIRED_PACKAGES.items() if importlib.util.find_spec(mod) is None]


def redact(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def classify_failure(output: str) -> str:
    """Child output (already redacted) -> plain message, from the exception on its last line."""
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", output) if ln.strip()]
    last = lines[-1] if lines else ""
    m = _EXC_LINE.match(last)
    name = m.group(1).rsplit(".", 1)[-1] if m else ""
    detail = (m.group(2) or "") if m else ""
    if name in _AUTH:
        return MSG_AUTH
    if name in _TIMEOUT:
        return MSG_TIMEOUT
    if name in _CONNECTION:
        return MSG_CONNECTION
    if name in _BUSY:
        return MSG_BUSY
    if name in _UNREADABLE or "no parsed predictions" in detail:
        return MSG_UNREADABLE
    if name == "RuntimeError" and "incomplete" in detail:
        return MSG_UNFINISHED
    if name == "RuntimeError":
        return MSG_SERVICE
    return f"SAM 3.1 failed ({name or 'unknown error'})." + LOG_HINT


Outline = tuple[list[np.ndarray], float, "int | None"]  # polygons, score, SAM object id (None if absent)


class VideoPrediction:
    """SAM 3.1's outlines for one video (specs/010-sam3-model data-model.md VideoPrediction), with the
    tracked object of every outline (feature 012, contracts/object-tracks.md)."""

    def __init__(self, width: int, height: int, frames: dict[int, list[Outline]],
                 seconds: float = 0.0, fps: float = 0.0) -> None:
        self.width, self.height = width, height
        self.frames = frames
        self.seconds = seconds
        self.fps = fps
        self._cache: tuple[object, np.ndarray] | None = None
        self.has_tracks = bool(frames) and fps > 0 and all(
            obj_id is not None for outlines in frames.values() for _, _, obj_id in outlines)
        self._tracks: dict[int, list[int]] = {}
        if self.has_tracks:
            for index in sorted(frames):
                for obj_id in {o for _, _, o in frames[index]}:
                    self._tracks.setdefault(obj_id, []).append(index)

    @property
    def frames_with_outlines(self) -> int:
        return len(self.frames)

    def _raster(self, frame_index: int, object_id: "int | None" = None) -> np.ndarray:
        """Outlines of one frame (all, or one object's) filled into one mask, cropped to even size like
        make_even."""
        key = (frame_index, object_id)
        if self._cache and self._cache[0] == key:
            return self._cache[1]
        full = np.zeros((self.height, self.width), dtype=np.uint8)
        polys = [p for polygons, _, obj in self.frames[frame_index] if object_id is None or obj == object_id
                 for p in polygons]
        if polys:
            cv2.fillPoly(full, polys, 1)
        full = full[: self.height - self.height % 2, : self.width - self.width % 2]
        self._cache = (key, full)
        return full

    @staticmethod
    def _fit(mask: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
        h, w = shape
        if mask.shape != (h, w):
            mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_NEAREST)
        return mask.astype(np.float32)

    def at(self, frame_index: int, shape: tuple[int, int]) -> tuple[np.ndarray, float]:
        outlines = self.frames.get(frame_index)
        h, w = shape
        if not outlines:
            return np.zeros((h, w), dtype=np.float32), 0.0
        return self._fit(self._raster(frame_index), shape), max(score for _, score, _ in outlines)

    def objects_at(self, frame_index: int, shape: tuple[int, int]) -> list[tuple[int, np.ndarray, float]]:
        """One mask per tracked object on this frame: [(object_id, mask, score)] (empty without tracks)."""
        if not self.has_tracks:
            return []
        out = []
        ids = sorted({o for _, _, o in self.frames.get(frame_index, [])})
        for obj_id in ids:
            score = max(s for _, s, o in self.frames[frame_index] if o == obj_id)
            out.append((obj_id, self._fit(self._raster(frame_index, obj_id), shape), score))
        return out

    def run_start_sec(self, object_id: int, frame_index: int, max_gap_frames: int = 1) -> float:
        """Time of the first frame of the uninterrupted run of `object_id`'s outlines that contains, or
        ends last before, `frame_index`. Outlined frames at most `max_gap_frames` frame indices apart
        belong to one run (1 = strictly consecutive; feature 012 research R4)."""
        frames = self._tracks.get(object_id)
        if not frames or self.fps <= 0:
            return frame_index / self.fps if self.fps > 0 else 0.0
        gap = max(1, int(max_gap_frames))
        pos = max(0, int(np.searchsorted(frames, frame_index, side="right")) - 1)
        while pos > 0 and frames[pos] - frames[pos - 1] <= gap:
            pos -= 1
        return min(frames[pos], frame_index) / self.fps


def load_annotations(path: Path, seconds: float = 0.0) -> VideoPrediction:
    """The script's annotations.json -> VideoPrediction; anything unexpected is an unreadable answer."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        width, height = int(data["width"]), int(data["height"])
        fps = float(data.get("fps") or 0.0)
        frames: dict[int, list[Outline]] = {}
        for frame in data["frames"]:
            outlines: list[Outline] = []
            for obj in frame.get("objects") or []:
                polygons = [np.asarray(p, dtype=np.int32).reshape(-1, 2) for p in obj.get("segmentation") or [] if p]
                score = obj.get("score")
                score = NO_SCORE if score is None else min(1.0, max(0.0, float(score)))
                obj_id = obj.get("object_id")
                outlines.append((polygons, score, None if obj_id is None else int(obj_id)))
            if outlines:
                frames[int(frame["frame_index"])] = outlines
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Sam3Error(MSG_UNREADABLE) from exc
    if width <= 0 or height <= 0:
        raise Sam3Error(MSG_UNREADABLE)
    return VideoPrediction(width, height, frames, seconds, fps)


def _write_clip(path: Path, frame_bgr: np.ndarray) -> None:
    """A short H.264 clip of one frame (even size), for "Test model"."""
    import imageio_ffmpeg

    h, w = frame_bgr.shape[:2]
    rgb = np.ascontiguousarray(frame_bgr[:, :, ::-1])
    gen = imageio_ffmpeg.write_frames(str(path), (w, h), fps=CLIP_FPS, codec="libx264", pix_fmt_in="rgb24",
                                      pix_fmt_out="yuv420p", macro_block_size=1, quality=8)
    gen.send(None)
    for _ in range(CLIP_FRAMES):
        gen.send(rgb.tobytes())
    gen.close()


class Sam3CrackModel:
    """PipeScout model for SAM 3.1 (data-model.md Sam3CrackModel). Loading makes no network call."""

    name = NAME
    cloud = True
    work_dir_name = "sam3"

    def __init__(self, script: str | Path, api_key: str, prompt: str = "crack", timeout_sec: float = 1800.0) -> None:
        if not (api_key or "").strip():
            raise Sam3Error(MSG_NO_KEY)
        missing = missing_packages()
        if missing:
            raise Sam3Error(
                f"SAM 3.1 needs the Python package{'s' if len(missing) > 1 else ''} {', '.join(missing)}. "
                "Install them with: pip install -r requirements.txt"
            )
        self.script = Path(script)
        if not self.script.is_file():
            raise Sam3Error(MSG_NO_SCRIPT)
        self._key = api_key.strip()
        self.prompt = prompt or "crack"
        self.timeout_sec = float(timeout_sec)

    # -- whole video (contracts/model-slot-video.md) -------------------------------------------------

    def predict_video(self, video_path: Path, work_dir: Path,
                      report: Callable[[float, str], None] | None = None) -> VideoPrediction:
        report = report or (lambda frac, text: None)
        work_dir = Path(work_dir)
        shutil.rmtree(work_dir, ignore_errors=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        env = dict(os.environ)
        env.update(META_API_KEY=self._key, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        cmd = [sys.executable, "-u", str(self.script), "--input", str(Path(video_path).resolve()),
               "--output", str(work_dir.resolve()), "--prompt", self.prompt]  # never --api-key (VII)

        state = {"frac": 0.0, "text": STAGE_SENDING, "reading": False}

        def bump(frac: float, text: str) -> None:
            frac = max(state["frac"], min(1.0, frac))
            if frac != state["frac"] or text != state["text"]:
                state["frac"], state["text"] = frac, text
                report(frac, text)

        def on_line(line: str) -> None:
            if line.startswith("Uploading video"):
                bump(0.02, STAGE_SENDING)
            elif line.startswith("Running SAM 3.1 inference"):
                bump(FINDING_AT, STAGE_FINDING)
            elif line.startswith("Generating overlay video"):
                state["reading"] = True
                bump(FINDING_AT, STAGE_READING)
            elif state["reading"]:
                m = _PERCENT.search(line)
                if m:
                    bump(FINDING_AT + (1 - FINDING_AT) * min(100, int(m.group(1))) / 100 * 0.99, STAGE_READING)

        report(0.0, STAGE_SENDING)
        t0 = time.monotonic()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    env=env, cwd=str(work_dir), creationflags=flags)
        except OSError as exc:
            raise Sam3Error(f"SAM 3.1 could not be started ({type(exc).__name__}).") from None

        chunks: list[str] = []

        def pump() -> None:
            buf = ""
            stream = proc.stdout
            while True:
                data = stream.read1(4096) if hasattr(stream, "read1") else stream.read(4096)
                if not data:
                    break
                text = data.decode("utf-8", errors="replace")
                chunks.append(text)
                buf += text
                parts = re.split(r"[\r\n]", buf)
                buf = parts.pop()
                for part in parts:
                    if part.strip():
                        on_line(part.strip())
            if buf.strip():
                on_line(buf.strip())

        reader = threading.Thread(target=pump, name="sam3-output", daemon=True)
        reader.start()
        timed_out = False
        try:
            proc.wait(timeout=self.timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            proc.wait()
        reader.join(timeout=10)
        seconds = time.monotonic() - t0

        output = redact("".join(chunks), self._key)
        (work_dir / "sam3_log.txt").write_text(output, encoding="utf-8")
        overlay = work_dir / "overlay.mp4"  # the script's own overlay; PipeScout draws its own (clarification)
        if overlay.exists():
            try:
                overlay.unlink()
            except OSError:
                log.warning("Could not delete %s", overlay)

        if timed_out:
            raise Sam3Error(MSG_TIMEOUT)
        if proc.returncode != 0:
            message = classify_failure(output)
            tail = "\n".join(output.strip().splitlines()[-5:])
            log.warning("SAM 3.1 run failed (exit %s): %s\n%s", proc.returncode, message, tail)
            raise Sam3Error(message)
        prediction = load_annotations(work_dir / "annotations.json", seconds)
        bump(1.0, STAGE_READING)
        log.info("SAM 3.1: %d frames with outlines in %.1f s", prediction.frames_with_outlines, seconds)
        return prediction

    # -- one frame ("Test model", bench) -------------------------------------------------------------

    def predict(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, float]:
        h0, w0 = frame_bgr.shape[:2]
        eh, ew = h0 - h0 % 2, w0 - w0 % 2
        if eh < 2 or ew < 2:
            raise Sam3Error("The test image is too small for SAM 3.1.")
        frame = np.ascontiguousarray(frame_bgr[:eh, :ew])
        with tempfile.TemporaryDirectory(prefix="pipescout-sam3-", ignore_cleanup_errors=True) as tmp:
            clip = Path(tmp) / "test.mp4"
            _write_clip(clip, frame)
            try:
                pred = self.predict_video(clip, Path(tmp) / "out")
            except Sam3Error as exc:
                raise Sam3Error(str(exc).replace(LOG_HINT, " Details are in the backend log.")) from None
        best_mask, best_score = np.zeros((eh, ew), dtype=np.float32), 0.0
        for i in range(CLIP_FRAMES):
            mask, score = pred.at(i, (eh, ew))
            if score > best_score:
                best_mask, best_score = mask, score
        out = np.zeros((h0, w0), dtype=np.float32)
        out[:eh, :ew] = best_mask
        return out, float(best_score)

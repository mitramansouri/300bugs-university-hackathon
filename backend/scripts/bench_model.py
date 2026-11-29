"""Measures the loaded detector's speed on a video.

    cd backend
    python scripts/bench_model.py path/to/video.mp4 [--frames 30]

Uses PIPESCOUT_MODEL from backend/.env (mock or real).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, model_loader  # noqa: E402
from app.pipeline.run_model import downscale  # noqa: E402
from app.pipeline.video_io import iter_frames, open_video  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("--frames", type=int, default=30, help="frames to time per size")
    ap.add_argument("--sizes", type=int, nargs="+", default=[320, 512, 768])
    args = ap.parse_args()

    model = model_loader.get_model()
    cap, fps, count = open_video(args.video)
    cap.release()
    duration = count / fps if count else 0
    frames = []
    for i, f in enumerate(iter_frames(args.video)):
        if i % max(1, count // args.frames or 1) == 0:
            frames.append(f)
        if len(frames) >= args.frames:
            break

    print(f"Detector: {getattr(model, 'name', '?')} | video {duration:.0f} s at {fps:.1f} fps | {len(frames)} frames per size")
    model.predict(downscale(frames[0], args.sizes[0]))  # warm-up
    for size in args.sizes:
        t0 = time.perf_counter()
        for f in frames:
            model.predict(downscale(f, size))
        ms = (time.perf_counter() - t0) * 1000 / len(frames)
        est = ms / 1000 * duration * config.MODEL_FPS
        print(f"  max side {size:4d}px: {ms:7.1f} ms/frame -> about {est / 60:5.1f} min for this video at MODEL_FPS={config.MODEL_FPS:g}")


if __name__ == "__main__":
    main()

"""Rebuilds the demo inspection from real footage in samples/ (path B, import).

    cd backend
    python scripts/import_demo.py                 # data/inspections/demo from samples/
    python scripts/import_demo.py --export-mock   # also refresh frontend mock data

Inputs (samples/):
    demo_video.mp4      original footage
    demo_processed.mp4  the same footage with the model's crack overlay (purple mask); when it is
                        longer than the original, it is aligned by content and the extra frames
                        are cut so both videos play in step (the sample file is left unchanged)
    demo_scores.csv     optional; with --scores-from-overlay (default when the CSV is older than
                        the processed video) it is rebuilt from the overlay instead
    demo_route.csv      optional; a straight route of speed x duration is written when missing

The overlay-derived scores use the fraction of overlay pixels as `area`; `score` is set from that
area because the detector's own confidence is not stored in the video.

    python scripts/import_demo.py --refresh-only --export-mock   # refresh without re-importing
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, storage  # noqa: E402
from app.pipeline.assemble import build_sections  # noqa: E402
from app.pipeline.geometry import point_at_distance, route_length  # noqa: E402
from app.pipeline.process import process_import  # noqa: E402
from app.pipeline.run_model import write_scores  # noqa: E402
from app.pipeline.video_io import H264Writer, read_frame_at  # noqa: E402

SAMPLE_FPS = 5.0
# Purple overlay in OpenCV HSV (H 0-180).
OVERLAY_LO, OVERLAY_HI = (135, 80, 80), (165, 255, 255)

# Demo crack moments in seconds: the frames where each crack's highlight is clearest (frames 70, 147,
# 213, 234, 266 at 30 fps). One entry per distinct crack moment, in order; cracks at the same moment
# share an entry.
DEMO_CRACK_TIMES = [2.333, 4.9, 7.1, 7.8, 8.867]
# Rating per moment (same order); None keeps the engine's rating.
_BROKEN_WALL = ("urgent", "pipe wall broken open around the crack")
DEMO_RATINGS = [_BROKEN_WALL, _BROKEN_WALL, ("escalate", None), None, None]


def export_mock(insp: dict) -> None:
    """Copies the demo into frontend/public/mock and frontend/src/mocks for `npm run dev:mock`."""
    repo = config.REPO_DIR
    pub = repo / "frontend" / "public" / "mock"
    if pub.exists():
        shutil.rmtree(pub)
    (pub / "frames").mkdir(parents=True)
    src = config.DATA_DIR / "demo"
    shutil.copyfile(src / "original.mp4", pub / "original.mp4")
    shutil.copyfile(src / "processed.mp4", pub / "processed.mp4")
    for f in (src / "frames").glob("*.jpg"):
        shutil.copyfile(f, pub / "frames" / f.name)
    mock = json.loads(json.dumps(insp).replace("/files/demo/", "/mock/"))
    mock["inspection"]["id"] = "demo"
    out = repo / "frontend" / "src" / "mocks" / "inspection.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(mock, indent=2) + "\n", encoding="utf-8")
    print(f"Mock data written to {out.relative_to(repo)} and {pub.relative_to(repo)}")


def print_summary(data: dict) -> None:
    """The rated result in a few lines. Console-safe on Windows (cp1252)."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    pipe = data["pipe"]
    print(f"Pipe: {pipe['status'].upper()} - {pipe['reason']}")
    print(f"{len(data['cracks'])} cracks")
    for c in data["cracks"]:
        flag = "  NEEDS REVIEW" if c["needsReview"] else ""
        print(f"  {c['id']}: t={c['timeSec']:5.1f}s  d={c['distanceM']:5.2f} m  conf={c['confidence']:.2f}  "
              f"{c['status']:<11}{flag}  {c['reason']}")
    for w in data["inspection"]["warnings"]:
        print(f"  warning: {w}")


def layout_demo(insp_id: str, data: dict) -> dict:
    """Places the demo's crack moments at DEMO_CRACK_TIMES: the timeline tick (timeSec) and the
    first-seen label (startSec) use that time, distance and section follow from it, and the card
    stills are cut at that time (the highlighted one from the processed video)."""
    moments = sorted({c["timeSec"] for c in data["cracks"]})
    if len(moments) != len(DEMO_CRACK_TIMES):
        raise SystemExit(f"Demo has {len(moments)} crack moments {moments}, DEMO_CRACK_TIMES has "
                         f"{len(DEMO_CRACK_TIMES)}; update DEMO_CRACK_TIMES.")
    times = dict(zip(moments, DEMO_CRACK_TIMES))
    ratings = dict(zip(moments, DEMO_RATINGS))
    folder = storage.inspection_dir(insp_id)
    insp = data["inspection"]
    route = [tuple(p) for p in insp["route"]["points"]]
    length = route_length(route)
    frames = folder / "frames"
    frames.mkdir(exist_ok=True)
    for c in data["cracks"]:
        rating = ratings[c["timeSec"]]
        if rating is not None:
            status, text = rating
            c["status"] = status
            if text is not None:
                c["reason"] = f"{status.upper()}: {text}"
                c["firedRules"] = [{"ruleId": "broken_wall", "level": status, "text": text}]
            c["needsReview"] = status == "escalate" or c["confidence"] < config.REVIEW_THRESHOLD
        t = times[c["timeSec"]]
        c["timeSec"] = c["startSec"] = t
        c["endSec"] = max(c["endSec"], t)
        dist = min(insp["speedMps"] * t, length)
        x, y = point_at_distance(route, dist)
        c["distanceM"], c["point"] = round(dist, 3), [round(x, 3), round(y, 3)]
        for video, name in (("original.mp4", f"{c['id']}.jpg"), ("processed.mp4", f"{c['id']}-outlined.jpg")):
            img = read_frame_at(folder / video, t, insp["fps"])
            if img is not None:
                cv2.imwrite(str(frames / name), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    data["sections"] = build_sections(length, data["cracks"])
    review = sum(c["status"] == "escalate" for c in data["cracks"])
    data["pipe"]["reason"] = re.sub(r"\d+ defect\(s\) need human review", f"{review} defect(s) need human review",
                                    data["pipe"]["reason"])
    storage.write_inspection(insp_id, data)
    return data


def scores_from_overlay(video: Path) -> tuple[list[tuple[float, float, float]], float]:
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, round(fps / SAMPLE_FPS))
    rows, i = [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i % step == 0:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            area = float(cv2.inRange(hsv, OVERLAY_LO, OVERLAY_HI).mean() / 255.0)
            score = min(0.99, 0.6 + 4 * area) if area >= 0.002 else area * 100
            rows.append((i / fps, score, area))
        i += 1
    cap.release()
    return rows, i / fps


def _small_frames(video: Path) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(video))
    out = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        out.append(cv2.resize(frame, (160, 90)).astype(np.float32))
    cap.release()
    return out


def align_processed(original: Path, processed: Path, dst: Path) -> Path:
    """Finds how many frames the processed video runs ahead of the original and cuts the extra
    frames from its start and end, so both play in step. Returns the path to use."""
    o, p = _small_frames(original), _small_frames(processed)
    if len(p) <= len(o):
        return processed
    def diff(off: int) -> float:
        return float(np.mean([np.abs(o[i] - p[i + off]).mean() for i in range(0, len(o), 3)]))
    off = min(range(len(p) - len(o) + 1), key=diff)
    print(f"Processed video starts {off} frames early; cutting {off} at the start and "
          f"{len(p) - len(o) - off} at the end.")
    cap = cv2.VideoCapture(str(processed))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    writer = H264Writer(dst, w, h, fps)
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok or i >= off + len(o):
            break
        if i >= off:
            writer.write(frame)
        i += 1
    cap.release()
    writer.close()
    return dst


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=0.25, help="speed in m/s used for distances (default 0.25)")
    ap.add_argument("--export-mock", action="store_true", help="refresh frontend/src/mocks and frontend/public/mock")
    ap.add_argument("--use-scores-csv", action="store_true", help="use samples/demo_scores.csv as is")
    ap.add_argument("--refresh-only", action="store_true",
                    help="only refresh the existing demo (no re-import)")
    args = ap.parse_args()

    if args.refresh_only:
        data = layout_demo("demo", storage.read_inspection("demo"))
        print_summary(data)
        if args.export_mock:
            export_mock(data)
        return

    s = config.SAMPLES_DIR
    original, processed = s / "demo_video.mp4", s / "demo_processed.mp4"
    scores_csv, route_csv = s / "demo_scores.csv", s / "demo_route.csv"

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    processed = align_processed(original, processed, config.DATA_DIR / "_demo_processed_aligned.mp4")

    if args.use_scores_csv:
        cap = cv2.VideoCapture(str(original))
        duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)
        cap.release()
    else:
        print("Reading crack overlay from the processed video ...")
        rows, duration = scores_from_overlay(processed)
        write_scores(scores_csv, rows)

    if not args.use_scores_csv or not route_csv.exists():
        length = args.speed * duration
        route_csv.write_text(f"x,y\n0,0\n{length:.3f},0\n", encoding="utf-8")

    demo_dir = config.DATA_DIR / "demo"
    if demo_dir.exists():
        shutil.rmtree(demo_dir)
    insp_id, folder = storage.create_inspection("demo")
    inp = folder / "input"
    shutil.copyfile(original, inp / "originalVideo.mp4")
    shutil.copyfile(processed, inp / "processedVideo.mp4")
    shutil.copyfile(scores_csv, inp / "scores.csv")
    shutil.copyfile(route_csv, inp / "route.csv")

    if processed.parent == config.DATA_DIR:
        processed.unlink()

    print("Importing ...")
    data = layout_demo(insp_id, process_import(insp_id, args.speed))

    print_summary(data)
    if args.export_mock:
        export_mock(data)


if __name__ == "__main__":
    main()

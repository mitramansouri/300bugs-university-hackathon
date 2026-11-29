"""Re-processes a saved SAM 3.1 inspection OFFLINE into a NEW inspection (feature 012, research R6).

    cd backend
    .venv\\Scripts\\python scripts\\replay_sam3.py insp-20261128-234451            # 0.1 m/s, straight route
    .venv\\Scripts\\python scripts\\replay_sam3.py insp-... --speed 0.2 --route r.csv

The saved inspection's own SAM 3.1 answer (sam3/raw_api_output.txt) is played back by the offline
stand-in for the `openai` package (backend/tests/fixtures/fake_openai), so the REAL vendored script
and the normal processing run unchanged, with no network and no key. The saved inspection is only
read, never changed. Use it to reproduce real cases after changing the pipeline.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
FAKE_OPENAI = BACKEND / "tests" / "fixtures" / "fake_openai"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inspection", help="id of a saved SAM 3.1 inspection, e.g. insp-20261128-234451")
    ap.add_argument("--speed", type=float, default=None, help="robot speed in m/s (default 0.1, marked as assumed)")
    ap.add_argument("--route", type=Path, default=None, help="route CSV (default: straight route, marked as assumed)")
    args = ap.parse_args()

    # Offline SAM 3.1: the child process finds the fake `openai` first and answers from the saved file.
    os.environ["PYTHONPATH"] = str(FAKE_OPENAI) + os.pathsep + os.environ.get("PYTHONPATH", "")
    os.environ["FAKE_SAM3_MODE"] = "replay"

    from app import config, storage
    from app.pipeline.process import process_upload
    from model_slot.sam3_model import Sam3CrackModel

    src = storage.inspection_dir(args.inspection)
    answer = src / "sam3" / "raw_api_output.txt"
    videos = sorted((src / "input").glob("video.*"))
    if not answer.is_file() or not videos:
        print(f"{args.inspection} has no saved SAM 3.1 answer (sam3/raw_api_output.txt) or no input video.")
        return 2
    os.environ["FAKE_SAM3_REPLAY"] = str(answer)

    new_id, folder = storage.create_inspection()
    shutil.copyfile(videos[0], folder / "input" / f"video{videos[0].suffix}")
    if args.route:
        shutil.copyfile(args.route, folder / "input" / "route.csv")
    model = Sam3CrackModel(script=config.SAM3_SCRIPT, api_key="replay-offline-no-key", prompt=config.SAM3_PROMPT,
                           timeout_sec=config.SAM3_TIMEOUT_SEC)
    data = process_upload(new_id, args.speed if args.speed is not None else 0.1, model,
                          assume_route=args.route is None, assume_speed=args.speed is None)

    tracks_path = folder / "analysis" / "tracks.json"
    tracks = json.loads(tracks_path.read_text(encoding="utf-8")) if tracks_path.exists() else {}
    defects = json.loads((folder / "analysis" / "defects.json").read_text(encoding="utf-8"))["defects"]
    objects = {d["defect_id"]: sorted({tracks[o.split("#", 1)[1]]["objectId"] for o in d["observation_ids"]
                                       if o.split("#", 1)[1] in tracks}) for d in defects}
    print(f"New inspection: {new_id} (from {args.inspection}, which is unchanged)")
    for c in data["cracks"]:
        print(f"  {c['id']} {c['defectId']}: first seen {c['startSec']:.3f} s, clearest {c['timeSec']:.3f} s, "
              f"status {c['status']}, SAM object(s) {objects.get(c['defectId'], [])}")
    if not data["cracks"]:
        print("  no cracks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

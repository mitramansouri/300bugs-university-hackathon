"""The crack rating engine seam (constitution Principle VIII; specs/009-pipe-analysis-engine/contracts/
engine-adapter.md). This is the ONLY PipeScout module that imports `pipe_analysis`.

Frames + crack masks + speed x time distances -> engine inputs (COCO RLE + run.json) in
<inspection>/analysis/ -> pipe_analysis -> defects.json -> mapped facts for inspection.json v2
(data-model.md Pipe, UnverifiedStretch, Crack)."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .. import config
from .extract import frame_has_crack

CRACK_CATEGORY = "crack"
# feature 012: one category per tracked model object, so the engine never joins two objects; rate()
# registers these names as crack names. Internal only: never shown to users (spec FR-010).
OBJECT_CATEGORY = "crack-object-{}"
TRACKS_FILE = "tracks.json"

# data-model.md UnverifiedStretch.causeText
CAUSE_TEXT = {
    "too_dark": "too dark",
    "blurred": "blurred",
    "pipe_center_not_found": "far end of the pipe not visible",
    "quality_unknown": "image missing",
    "no_frames": "no frames",
    "no_distance": "no distance",
}

# Engine limitations that describe the teammate's training set, not PipeScout's detector.
_SKIP_LIMITATIONS = ("Model trained on",)
PIPESCOUT_LIMITATION = "Distances are estimated from the video time, not measured."


class AnalysisError(RuntimeError):
    """User-safe message for a failed rating step (FR-015)."""


def _engine():
    """Import the vendored engine (pipe-analysis/ at the repo root, or PIPE_ANALYSIS_DIR)."""
    root = str(config.PIPE_ANALYSIS_DIR)
    if root not in sys.path:
        sys.path.insert(0, root)
    from pipe_analysis import config as engine_config, io_output, masks, pipeline, render

    return engine_config, io_output, masks, pipeline, render


def rle_encode(mask: np.ndarray) -> dict:
    """Binary HxW mask -> COCO uncompressed RLE (column-major, starts with a background run)."""
    h, w = mask.shape
    flat = (mask.T.reshape(-1) > 0).astype(np.int8)
    d = np.diff(np.concatenate([[0], flat, [0]]))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    counts: list[int] = []
    pos = 0
    for s, e in zip(starts, ends):
        counts += [int(s - pos), int(e - s)]
        pos = int(e)
    if pos < flat.size:
        counts.append(int(flat.size - pos))
    return {"size": [int(h), int(w)], "counts": counts}


def _opened(binary: np.ndarray) -> np.ndarray:
    return cv2.morphologyEx(binary.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def crack_components(binary: np.ndarray) -> list[np.ndarray]:
    """research R3: light opening, then pieces closer than ~1% of the short side form one crack."""
    m = _opened(binary)
    if not m.any():
        return []
    k = max(3, int(round(0.01 * min(m.shape))) | 1)
    closed = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, labels = cv2.connectedComponents(closed, connectivity=8)
    out = []
    for j in range(1, n):
        part = (labels == j) & (m > 0)
        if part.any():
            out.append(part.astype(np.uint8))
    return out


@dataclass
class _FrameRec:
    name: str
    time_sec: float
    score: float
    width: int
    height: int
    crack: bool


@dataclass
class AnalysisRecorder:
    """Collects the frames given to the engine while a path samples the video."""

    folder: Path
    frames: list[_FrameRec] = field(default_factory=list)
    annotations: list[dict] = field(default_factory=list)
    categories: dict[str, int] = field(default_factory=lambda: {CRACK_CATEGORY: 1})
    tracks: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.dir = Path(self.folder) / "analysis"
        (self.dir / "images").mkdir(parents=True, exist_ok=True)

    def _category(self, name: str) -> int:
        if name not in self.categories:
            self.categories[name] = len(self.categories) + 1
        return self.categories[name]

    def add(self, time_sec: float, frame_bgr: np.ndarray, mask: np.ndarray | None, score: float,
            area: float | None = None,
            objects: list[tuple[int, np.ndarray, float, float]] | None = None) -> None:
        """mask: crack likelihood (0..1) or binary, any size; area: crack-pixel share used by the
        frame gate (defaults to the mask's share of pixels >= MASK_PIXEL_THRESHOLD).
        objects (feature 012, contracts/object-tracks.md): [(object_id, mask, score, run_start_sec)]
        from a model with object tracks; each object then becomes ONE annotation in its own category."""
        h0, w0 = frame_bgr.shape[:2]
        s = min(1.0, config.ANALYSIS_MAX_SIDE / max(h0, w0))
        img = frame_bgr if s >= 1 else cv2.resize(frame_bgr, (max(2, round(w0 * s)), max(2, round(h0 * s))),
                                                  interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
        name = f"f{len(self.frames):05d}.jpg"
        cv2.imwrite(str(self.dir / "images" / name), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        binary = None
        if mask is not None:
            mask = np.asarray(mask, dtype=np.float32)
            if mask.shape != (h, w):
                mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_LINEAR)
            binary = mask >= config.MASK_PIXEL_THRESHOLD
            if area is None:
                area = float(binary.mean())
        crack = binary is not None and frame_has_crack(score, area or 0.0)
        image_id = len(self.frames) + 1
        if crack and objects is not None:
            for obj_id, obj_mask, obj_score, run_start in objects:
                obj_mask = np.asarray(obj_mask, dtype=np.float32)
                if obj_mask.shape != (h, w):
                    obj_mask = cv2.resize(obj_mask, (w, h), interpolation=cv2.INTER_NEAREST)
                part = _opened(obj_mask >= config.MASK_PIXEL_THRESHOLD)  # one piece per object (research R3)
                if not part.any():
                    continue
                ann_id = len(self.annotations) + 1
                self.annotations.append({
                    "id": ann_id, "image_id": image_id,
                    "category_id": self._category(OBJECT_CATEGORY.format(obj_id)),
                    "segmentation": rle_encode(part), "score": round(float(obj_score), 4),
                })
                self.tracks[str(ann_id)] = {"objectId": int(obj_id),
                                            "runStartSec": round(min(float(run_start), float(time_sec)), 3)}
        elif crack:
            for part in crack_components(binary):
                self.annotations.append({
                    "id": len(self.annotations) + 1, "image_id": image_id, "category_id": 1,
                    "segmentation": rle_encode(part), "score": round(float(score), 4),
                })
        self.frames.append(_FrameRec(name, round(float(time_sec), 3), float(score), w, h, crack))

    @property
    def crack_frames(self) -> int:
        return sum(1 for f in self.frames if f.crack)

    def finish(self, insp_id: str, created_at: str, speed_mps: float, route_length_m: float) -> Path:
        """Writes coco.json and run.json (distances = speed x time, clamped to the route end)."""
        coco = {
            "images": [{"id": i + 1, "file_name": f.name, "width": f.width, "height": f.height}
                       for i, f in enumerate(self.frames)],
            "annotations": self.annotations,
            "categories": [{"id": cid, "name": name} for name, cid in self.categories.items()],
        }
        run = {
            "schema_version": "1.0", "pipe_id": insp_id, "run_label": created_at[:10] or insp_id,
            "source": "robot", "pipe_length_m": round(max(route_length_m, 1e-3), 3),
            "frames": [{"file_name": f.name, "timestamp_s": f.time_sec,
                        "distance_m": round(min(speed_mps * f.time_sec, route_length_m), 4),
                        "distance_source": "speed_time", "score": round(f.score, 4)} for f in self.frames],
        }
        (self.dir / "coco.json").write_text(json.dumps(coco), encoding="utf-8")
        (self.dir / "run.json").write_text(json.dumps(run, indent=1), encoding="utf-8")
        if self.tracks:
            (self.dir / TRACKS_FILE).write_text(json.dumps(self.tracks, indent=1), encoding="utf-8")
        return self.dir


@dataclass
class EngineResult:
    pipe: dict
    defects: list[dict]
    warnings: list[str]
    analysis_dir: Path | None = None


def rate(analysis_dir: Path, *, coarse_masks: bool) -> EngineResult:
    """Runs the engine on analysis_dir (contracts/engine-adapter.md "Engine call")."""
    analysis_dir = Path(analysis_dir)
    try:
        engine_config, io_output, _, pipeline, render = _engine()
        cfg = engine_config.load_config()
        if coarse_masks:  # same switch as the engine CLI's --coarse-masks (research R4)
            cfg["rules"]["use_width_rules"] = False
            cfg["rules"]["use_branching_rules"] = False
        # feature 012 research R2: per-object categories are cracks to the engine's rules (in memory
        # only; thresholds.toml is untouched). The engine never merges two different categories.
        names = cfg["classes"]["crack_names"]
        for cat in json.loads((analysis_dir / "coco.json").read_text(encoding="utf-8")).get("categories", []):
            if cat["name"].lower() not in {n.lower() for n in names}:
                names.append(cat["name"])
        result = pipeline.analyze(analysis_dir / "coco.json", analysis_dir / "images", analysis_dir / "run.json",
                                  None, cfg)
        pipeline.mark_ai_not_requested(result, cfg)
        render.render_annotated(result, analysis_dir / "annotated")
        render.write_summary_txt(result, analysis_dir / "summary.txt")
        data = io_output.build(result, {"summary_txt": "summary.txt", "unrolled_png": None,
                                        "annotated_dir": "annotated"})
        io_output.write_json(data, analysis_dir / "defects.json")
    except Exception as e:  # InputError, ConfigError, MaskError, anything else
        first = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        raise AnalysisError(f"The crack rating step failed: {first}") from e
    run = json.loads((analysis_dir / "run.json").read_text(encoding="utf-8"))
    tracks_path = analysis_dir / TRACKS_FILE
    tracks = json.loads(tracks_path.read_text(encoding="utf-8")) if tracks_path.exists() else None
    out = map_engine_output(data, run["frames"], tracks)
    out.analysis_dir = analysis_dir
    return out


def _first_seen(observation_ids: list[str], times: dict[str, float], tracks: dict | None) -> float | None:
    """feature 012 research R5: the model's run start of the defect's earliest observation, when every
    observation of the defect comes from a tracked object; otherwise None (keep the sampled time)."""
    if not tracks:
        return None
    entries = []
    for oid in observation_ids:
        frame, _, ann = oid.partition("#")
        if ann not in tracks or frame not in times:
            return None
        entries.append((times[frame], float(tracks[ann]["runStartSec"])))
    return min(entries)[1] if entries else None


def _clock(v):
    return None if v is None else round(float(v), 2)


def map_engine_output(data: dict, run_frames: list[dict], tracks: dict | None = None) -> EngineResult:
    """defects.json + run.json frames (+ tracks.json, feature 012) -> data-model.md Pipe and Crack facts
    (pure; unit-tested)."""
    times = {f["file_name"]: float(f["timestamp_s"]) for f in run_frames}
    scores = {f["file_name"]: float(f.get("score", 0.0)) for f in run_frames}
    frame_info = {f["frame_id"]: f for f in data.get("frames", [])}
    ordered = sorted(times.values())
    dt = (ordered[-1] - ordered[0]) / (len(ordered) - 1) if len(ordered) > 1 else 0.0

    defects = []
    for d in data["defects"]:
        obs_frames = sorted({oid.split("#", 1)[0] for oid in d["observation_ids"]}, key=lambda n: times.get(n, 0.0))
        obs_times = [times[n] for n in obs_frames if n in times]
        best = d["best_frame"]
        g = d["geometry"]
        clock = _clock(g.get("clock"))
        note = None
        if clock is None:
            note = g.get("clock_note") or (frame_info.get(best) or {}).get("center_note") or "position on the pipe unknown"
        conf = [scores[n] for n in obs_frames if n in scores]
        time_sec = round(times.get(best, obs_times[0] if obs_times else 0.0), 3)
        start = round(min(obs_times), 3) if obs_times else 0.0
        tracked = _first_seen(d["observation_ids"], times, tracks)
        if tracked is not None:
            start = round(min(tracked, start, time_sec), 3)  # frame-exact, never after its own samples
        defects.append({
            "defectId": d["defect_id"],
            "timeSec": time_sec,
            "startSec": start,
            "endSec": round(max(obs_times) + dt, 3) if obs_times else 0.0,
            "confidence": round(sum(conf) / len(conf), 3) if conf else 0.0,
            "status": d["status"],
            "reason": d["reason"],
            "firedRules": [{"ruleId": fr["rule_id"], "level": fr["level"], "text": fr["text"]}
                           for fr in d.get("fired_rules", [])],
            "clock": clock,
            "clockFrom": _clock(g.get("clock_from")) if clock is not None else None,
            "clockTo": _clock(g.get("clock_to")) if clock is not None else None,
            "spanDeg": round(float(g["span_deg"]), 1) if g.get("span_deg") is not None else None,
            "orientation": g.get("orientation") if g.get("orientation") in ("circumferential", "longitudinal", "mixed") else None,
            "positionNote": note,
            "annotatedImage": d.get("annotated_image"),
        })

    p = data["pipe"]
    stretches = [{
        "fromM": round(float(u["from_m"]), 3), "toM": round(float(u["to_m"]), 3),
        "lengthM": round(float(u["length_m"]), 3), "cause": u["cause"],
        "causeText": CAUSE_TEXT.get(u["cause"], u["cause"].replace("_", " ")),
    } for u in p.get("unverified_stretches") or []]
    limitations = [s for s in data.get("limitations", []) if not s.startswith(_SKIP_LIMITATIONS)]
    pipe = {
        "status": p["status"],
        "reason": p["reason"],
        "verifiedLengthM": p.get("verified_length_m"),
        "unverifiedLengthM": p.get("unverified_length_m"),
        "unverifiedShare": p.get("unverified_share"),
        "unverifiedStretches": stretches,
        "limitations": limitations + [PIPESCOUT_LIMITATION],
        "engine": data.get("generated_by", "pipe_analysis"),
    }
    return EngineResult(pipe=pipe, defects=defects, warnings=list(data.get("warnings", [])))


def decode_for_test(segmentation: dict, h: int, w: int) -> np.ndarray:
    """The engine's own decoder (test helper: RLE round trip)."""
    return _engine()[2].decode(segmentation, h, w)

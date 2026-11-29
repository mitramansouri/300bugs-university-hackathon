"""Orchestration: load -> quality/view -> geometry -> defects -> rules -> summary."""

from __future__ import annotations

from dataclasses import dataclass, field

from pipe_analysis import (compare, coverage, geometry, io_input, masks, merge, pipe_center, quality,
                           rules, summary)
from pipe_analysis.models import Defect, Frame, FrameQuality, Mode, Observation, PipeSummary


@dataclass
class Result:
    mode: Mode
    pipe_id: str
    run_label: str
    run_meta: dict
    frames: list[Frame]
    observations: list[Observation]
    defects: list[Defect]
    summary: PipeSummary
    cfg: dict
    previous: dict | None = None
    warnings: list[str] = field(default_factory=list)
    previous_only: list[dict] = field(default_factory=list)
    ai_limitations: list[str] = field(default_factory=list)  # 002 FR-004


def observe_frame(frame: Frame, anns: list[dict], categories: dict[int, str], mode: Mode,
                  diameter_mm: float | None, cfg: dict, warnings: list[str]) -> list[Observation]:
    """Quality + view of one frame, then one Observation per annotation."""
    gray = io_input.read_gray(frame.image_path)
    if gray is not None and gray.shape[:2] != (frame.height, frame.width):
        warnings.append(f"{frame.frame_id}: image size {gray.shape[1]}x{gray.shape[0]} differs from COCO "
                        f"{frame.width}x{frame.height}")
    frame.quality, frame.quality_reason = quality.assess_quality(gray, cfg)
    pipe_center.detect_view(frame, gray, mode, cfg)

    items = []
    for a in sorted(anns, key=lambda a: a["id"]):
        m = masks.decode(a["segmentation"], frame.height, frame.width, warnings,
                         where=f"{frame.frame_id}#{a['id']}")
        if int(m.sum()) < cfg["geometry"]["min_mask_px"]:
            continue
        items.append((a, m))
    sizes = geometry.cluster_sizes([m for _, m in items], frame.image_size, cfg)
    obs = []
    for (a, m), size in zip(items, sizes):
        geo = geometry.measure(m, frame.view, frame.center_xy, frame.image_size, diameter_mm, cfg,
                               frame.center_note)
        geo.cluster_size = size
        ys, xs = m.nonzero()
        obs.append(Observation(
            obs_id=f"{frame.frame_id}#{a['id']}", frame_id=frame.frame_id, annotation_id=a["id"],
            class_name=categories[a["category_id"]], model_score=a.get("score"),
            area_px=int(m.sum()),
            bbox_px=[int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
            geometry=geo, segmentation=a["segmentation"],
        ))
    return obs


def defect_from_observation(o: Observation, frame: Frame, mode: Mode) -> Defect:
    d = Defect(
        defect_id="", class_name=o.class_name, best_frame=o.frame_id, view=frame.view,
        geometry=o.geometry, observation_ids=[o.obs_id], model_score=o.model_score,
        usable=frame.quality == FrameQuality.USABLE, best_quality=frame.quality.value,
        center_note=frame.center_note, best_obs=o,
    )
    if mode == Mode.RUN and frame.distance_m is not None:
        d.distance_m = d.seen_from_m = d.seen_to_m = frame.distance_m
        d.distance_note = "camera position at best frame (crack is slightly ahead)"
    elif mode == Mode.RUN:
        d.distance_note = "no distance for this frame"
    return d


def analyze(coco_path, images_dir, run_path=None, previous_path=None, cfg: dict | None = None) -> Result:
    inp = io_input.load_inputs(coco_path, images_dir, run_path)
    pipe_id = str(inp.run_meta.get("pipe_id", "unknown"))
    previous = io_input.load_previous(previous_path, pipe_id) if previous_path else None
    diameter = inp.run_meta.get("diameter_mm")
    warnings = list(inp.warnings)

    frame_by_id = {f.frame_id: f for f in inp.frames}
    observations: list[Observation] = []
    for f in inp.frames:
        observations += observe_frame(f, inp.anns_by_image.get(f.image_id, []), inp.categories,
                                      inp.mode, diameter, cfg, warnings)

    cov, previous_only, change_counts = None, [], None
    if inp.mode == Mode.RUN:
        defects = merge.merge_observations(observations, frame_by_id, cfg)
        defects.sort(key=lambda d: (d.distance_m is None, d.distance_m or 0.0, d.best_frame))
        cov = coverage.compute_coverage(inp.frames, cfg, inp.run_meta.get("pipe_length_m"))
    else:
        defects = [defect_from_observation(o, frame_by_id[o.frame_id], inp.mode) for o in observations]
    for i, d in enumerate(defects, 1):
        d.defect_id = f"D-{i:03d}"
    if previous is not None and inp.mode == Mode.RUN:
        previous_only, change_counts = compare.compare(defects, previous, cov, cfg)  # before rating
    for d in defects:
        rules.rate(d, cfg)

    summ = summary.build_summary(defects, inp.frames, inp.mode, pipe_id, cfg, diameter, cov, change_counts)
    return Result(inp.mode, pipe_id, inp.run_label, inp.run_meta, inp.frames, observations, defects,
                  summ, cfg, previous, warnings, previous_only)


def ai_limitation(model: str, dataset: str) -> str:
    return f"Frames and measurements were sent to an external AI service ({model}) for: {dataset}."


def run_ai(result: Result, out_dir, client, cfg: dict, cache_dir=None, requested_ids=(),
           unavailable_reason: str | None = None) -> None:
    """002 AI step, after rating and rendering: second opinions + ai_summary + FR-004 limitation.

    `client` None means the AI is unavailable (reason given); statuses are never changed here."""
    from pipe_analysis.ai import client as ai_client, opinion

    model = client.model if client is not None else cfg["ai"]["model"]
    if not cfg["ai"]["enabled"]:
        for d in result.defects:
            d.ai_opinion = opinion.base_opinion("not_requested", model, "AI switched off ([ai] enabled = false)")
    else:
        opinion.run_opinions(result, client, cfg, out_dir, cache_dir, requested_ids, unavailable_reason)
        if client is not None and not isinstance(client, ai_client.FakeAI):
            result.ai_limitations = [ai_limitation(model, f"pipe {result.pipe_id}, run {result.run_label}")]
        elif isinstance(client, ai_client.FakeAI):
            result.ai_limitations = ["AI opinions in this output are fake test answers (no model was called)."]
    result.summary.ai_summary = summary.ai_summary(result.defects, model)


def mark_ai_not_requested(result: Result, cfg: dict) -> None:
    """Without --ai: every defect says so explicitly (T008)."""
    from pipe_analysis.ai.opinion import base_opinion

    for d in result.defects:
        d.ai_opinion = base_opinion("not_requested", cfg["ai"]["model"], "AI step not run (no --ai)")

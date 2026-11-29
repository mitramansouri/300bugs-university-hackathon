"""Run mode: observations of the same crack on consecutive frames -> one Defect (research R11)."""

from __future__ import annotations

from pipe_analysis.models import Defect, Frame, FrameQuality, Geometry, Observation, ViewType

DIST_NOTE = "camera position at best frame (crack is slightly ahead)"


def in_arc(a: float, start: float, span: float) -> bool:
    return (a - start) % 360.0 <= span


def center_gap_deg(c1: float, c2: float) -> float:
    d = abs(c1 - c2) % 360.0
    return min(d, 360.0 - d)


def same_place(g1: Geometry, g2: Geometry, max_center_gap: float) -> tuple[bool, float]:
    """Do two tunnel geometries describe the same spot on the pipe wall? -> (match, centre gap)."""
    if g1.clock is None or g2.clock is None:
        return False, 999.0
    s1, s2 = g1.clock_from * 30.0, g2.clock_from * 30.0
    sp1, sp2 = g1.span_deg or 0.0, g2.span_deg or 0.0
    gap = center_gap_deg(g1.clock * 30.0, g2.clock * 30.0)
    overlap = in_arc(s2, s1, sp1) or in_arc(s1, s2, sp2)
    return overlap or gap <= max_center_gap, gap


def defect_from_group(group: list[Observation], frames: dict[str, Frame]) -> Defect:
    usable = [o for o in group if frames[o.frame_id].quality == FrameQuality.USABLE]
    pool = usable or group
    best = max(pool, key=lambda o: (o.area_px, o.obs_id))
    bf = frames[best.frame_id]
    dists = [frames[o.frame_id].distance_m for o in group if frames[o.frame_id].distance_m is not None]
    scores = [o.model_score for o in group if o.model_score is not None]
    return Defect(
        defect_id="", class_name=best.class_name, best_frame=best.frame_id, view=bf.view,
        geometry=best.geometry, observation_ids=[o.obs_id for o in group],
        distance_m=bf.distance_m, distance_note=DIST_NOTE if bf.distance_m is not None else "no distance for this frame",
        seen_from_m=min(dists) if dists else None, seen_to_m=max(dists) if dists else None,
        model_score=max(scores) if scores else None,
        usable=bool(usable), best_quality=bf.quality.value, center_note=bf.center_note, best_obs=best,
    )


def _placed(o: Observation, frames: dict[str, Frame]) -> bool:
    f = frames[o.frame_id]
    return f.view == ViewType.TUNNEL and o.geometry.clock is not None and f.distance_m is not None


def _chain_target(groups: list[list[Observation]], o: Observation, frames: dict[str, Frame], m: dict,
                  unplaced_tail_only: bool) -> list[Observation] | None:
    """chain_unplaced: the most recent group of the same class whose last observation is within
    merge_distance_m (for placed observations: only groups whose last observation has no clock)."""
    d = frames[o.frame_id].distance_m
    if d is None:
        return None
    best, best_d = None, None
    for g in groups:
        last = g[-1]
        ld = frames[last.frame_id].distance_m
        if (ld is None or last.class_name != o.class_name or d - ld > m["merge_distance_m"]
                or any(x.frame_id == o.frame_id for x in g)
                or (unplaced_tail_only and _placed(last, frames))):
            continue
        if best_d is None or ld > best_d:
            best, best_d = g, ld
    return best


def merge_observations(observations: list[Observation], frames: dict[str, Frame], cfg: dict) -> list[Defect]:
    """Greedy, in distance order. Tunnel observations join an open group when the distance gap
    is <= merge_distance_m and the clock arcs overlap or their centres are close. Observations
    without a clock (close-up / unknown view) are never merged, unless `chain_unplaced` is on:
    then they join the most recent group within merge_distance_m (a moving camera sees one crack
    on consecutive frames even when the pipe centre is not found), and a placed observation may
    continue such a group."""
    m = cfg["merge"]
    chain = bool(m.get("chain_unplaced", False))
    obs = sorted(observations, key=lambda o: (frames[o.frame_id].distance_m or 0.0, o.obs_id))
    groups: list[list[Observation]] = []
    for o in obs:
        f = frames[o.frame_id]
        if not _placed(o, frames):
            target = _chain_target(groups, o, frames, m, unplaced_tail_only=False) if chain else None
            if target is None:
                groups.append([o])
            else:
                target.append(o)
            continue
        best_group, best_gap = None, None
        for g in groups:
            last = g[-1]
            lf = frames[last.frame_id]
            if (lf.view != ViewType.TUNNEL or last.geometry.clock is None or lf.distance_m is None
                    or last.class_name != o.class_name or any(x.frame_id == o.frame_id for x in g)):
                continue
            if f.distance_m - lf.distance_m > m["merge_distance_m"]:
                continue
            match, gap = same_place(last.geometry, o.geometry, m["merge_max_center_gap_deg"])
            if match and (best_gap is None or gap < best_gap):
                best_group, best_gap = g, gap
        if best_group is None and chain:
            best_group = _chain_target(groups, o, frames, m, unplaced_tail_only=True)
        if best_group is None:
            groups.append([o])
        else:
            best_group.append(o)
    return [defect_from_group(g, frames) for g in groups]

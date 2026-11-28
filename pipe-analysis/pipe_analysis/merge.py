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
    located = [o for o in pool if frames[o.frame_id].view != ViewType.UNKNOWN]
    pool = located or pool  # a frame where the position is known beats a bigger mask without one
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


def track_groups(observations: list[Observation], frames: dict[str, Frame], cfg: dict) -> list[list[Observation]]:
    """Observations with the same (class, track_id) -> one group, in distance order. A track is split
    where two consecutive observations with known clock positions are clearly not the same place."""
    m = cfg["merge"]
    by_track: dict[tuple, list[Observation]] = {}
    for o in observations:
        by_track.setdefault((o.class_name, str(o.track_id)), []).append(o)
    groups = []
    for track in by_track.values():
        track.sort(key=lambda o: (frames[o.frame_id].distance_m or 0.0, o.obs_id))
        cur, last_located = [], None
        for o in track:
            if o.geometry.clock is not None and last_located is not None and \
                    not same_place(last_located.geometry, o.geometry, m["merge_max_center_gap_deg"])[0]:
                groups.append(cur)
                cur = []
            cur.append(o)
            if o.geometry.clock is not None:
                last_located = o
        groups.append(cur)
    return groups


def merge_observations(observations: list[Observation], frames: dict[str, Frame], cfg: dict) -> list[Defect]:
    """Tracked observations (annotation `track_id`, when [merge] use_track_ids) are grouped by track.
    The rest: greedy, in distance order. Tunnel observations join an open group when the distance gap
    is <= merge_distance_m and the clock arcs overlap or their centres are close. Observations
    without a clock (close-up / unknown view) are never merged."""
    m = cfg["merge"]
    tracked = [o for o in observations if m["use_track_ids"] and o.track_id is not None]
    tracked_ids = {o.obs_id for o in tracked}
    groups: list[list[Observation]] = track_groups(tracked, frames, cfg) if tracked else []
    obs = sorted((o for o in observations if o.obs_id not in tracked_ids),
                 key=lambda o: (frames[o.frame_id].distance_m or 0.0, o.obs_id))
    for o in obs:
        f = frames[o.frame_id]
        if f.view != ViewType.TUNNEL or o.geometry.clock is None or f.distance_m is None:
            groups.append([o])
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
        if best_group is None:
            groups.append([o])
        else:
            best_group.append(o)
    return [defect_from_group(g, frames) for g in groups]

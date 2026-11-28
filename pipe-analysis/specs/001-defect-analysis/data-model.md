# Data Model: Defect Analysis

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Internal entities are plain Python dataclasses. Field names are identical to the keys in
`defects.json` ([contracts/defects.schema.json](contracts/defects.schema.json)). Units are in the
field name (`_m`, `_mm`, `_deg`, `_px`). "n/a" values are `null` in JSON and always come with a
`*_note` string explaining why.

## Enumerations

| Name | Values |
| --- | --- |
| `Status` | `ok`, `monitor`, `plan_repair`, `urgent`, `escalate` |
| `ViewType` | `tunnel`, `close_up`, `unknown` |
| `FrameQuality` | `usable`, `too_dark`, `blurred`, `unknown` |
| `Orientation` | `longitudinal`, `circumferential`, `mixed`, `null` (+ note) |
| `ChangeLabel` | `new`, `grown`, `unchanged`, `shrunk`, `not_found`, `not_verified_this_run`, `null` (no previous run) |
| `Mode` | `still_images` (no run.json), `run` (with distances) |

Status ladder: `ok < monitor < plan_repair < urgent`. `escalate` sits outside the ladder and
always wins in the pipe summary unless an `urgent` defect exists. In that case both are reported:
status `urgent`, and the reason mentions the escalations.

## Run (input)

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `pipe_id` | str | run mode | `"unknown"` in still-image mode |
| `run_label` | str | no | e.g. `"2026-11-28"`, used in the output folder name; default is the COCO file stem |
| `inspection_date` | str (ISO date) | no | |
| `diameter_mm` | float > 0 | no | enables mm lengths |
| `pipe_length_m` | float > 0 | no | otherwise derived from frame distances |
| `source` | str | no | `robot` / `cctv` / `synthetic` |
| `frames` | Frame[] | yes | ≥ 1 |

Validation: unique `file_name` values; every COCO image has a run entry in run mode (missing
entries are an error naming the file); `distance_m` ≥ 0.

## Frame

| Field | Type | Notes |
| --- | --- | --- |
| `frame_id` | str | = COCO `file_name` |
| `image_path` | str \| null | resolved from `--images` dir; null if not found |
| `timestamp_s` | float \| null | |
| `distance_m` | float \| null | null → interpolated by timestamp if possible (`distance_note: "interpolated"`), else frame becomes unverified |
| `distance_source` | str \| null | `odometry` / `camera_tracking` / `counter_ocr` / `manual` / `synthetic` |
| `quality` | FrameQuality | |
| `quality_reason` | str | e.g. `"mean brightness 23 < 40"` |
| `view` | ViewType | |
| `view_source` | `input` \| `detected` | |
| `center_xy` | [float, float] \| null | pipe center in pixels (tunnel only) |
| `center_note` | str \| null | e.g. `"pipe center not found: no dark blob"` |
| `image_size` | [int, int] | width, height |

## Observation (one crack region in one frame)

| Field | Type | Notes |
| --- | --- | --- |
| `obs_id` | str | `"<frame_id>#<annotation_id>[.<component>]"` |
| `frame_id` | str | |
| `annotation_id` | int | from COCO |
| `class_name` | str | COCO category name |
| `model_score` | float \| null | raw, never converted |
| `area_px` | int | mask pixel count |
| `bbox_px` | [x, y, w, h] | |
| `geometry` | Geometry | |

## Geometry (measurements of one observation, or of the best observation of a defect)

| Field | Type | Tunnel | Close-up |
| --- | --- | --- | --- |
| `clock` | float (0.5 steps, 12 = top) | ✓ | null + note |
| `clock_from`, `clock_to` | float | ✓ | null |
| `span_deg` | float [0, 360] | ✓ | null |
| `orientation` | Orientation | ✓ | null + `"not available (close-up view)"` |
| `image_orientation` | `horizontal`/`vertical`/`diagonal` | ✓ | ✓ |
| `length_px` | float | ✓ | ✓ |
| `length_rel` | float | length / image diagonal | same |
| `length_mm` | float \| null | circumferential: span × D/2; longitudinal: from distance range (merged only) | null |
| `length_mm_note` | str \| null | e.g. `"no diameter given"` | `"close-up view"` |
| `width_px_median`, `width_px_max` | float | ✓ | ✓ |
| `width_rel` | float | width_max / r_mean | width_max / image short side |
| `width_approximate` | bool | always `true` | always `true` |
| `arms` | int | skeleton endpoints after pruning (2 = simple crack) | ✓ |
| `branch_points` | int | | |
| `cluster_size` | int | cracks in the same frame within the cluster gap, incl. self | ✓ |
| `radial_extent_px`, `arc_extent_px` | float | inputs to orientation, kept for the reason text | null |

## Defect

| Field | Type | Notes |
| --- | --- | --- |
| `defect_id` | str | `D-001`… ordered by distance (run) or by frame/annotation (still images) |
| `class_name` | str | |
| `distance_m` | float \| null | distance of best frame; null in still-image mode |
| `distance_note` | str | `"camera position at best frame (crack is slightly ahead)"` / `"no distance (still image)"` / `"interpolated"` |
| `seen_from_m`, `seen_to_m` | float \| null | range of frames where observed |
| `best_frame` | str | frame_id |
| `observation_count` | int | |
| `observation_ids` | str[] | |
| `view` | ViewType | of best frame |
| `geometry` | Geometry | from best frame (+ merged longitudinal length) |
| `model_score` | float \| null | max over observations |
| `model_score_note` | str | constant `"raw model score, not a probability"` |
| `status` | Status | |
| `reason` | str | one line, mandatory, non-empty |
| `fired_rules` | {rule_id, level, value, threshold, text}[] | full trace behind the reason |
| `change` | Change \| null | null when no previous run |

Rule: `status` and `reason` are always set together. A defect without a reason is a validation
error in `io_output`.

## Change (vs previous run)

| Field | Type | Notes |
| --- | --- | --- |
| `label` | ChangeLabel | |
| `previous_defect_id` | str \| null | |
| `measure` | `length_mm` / `span_deg` / `length_px` \| null | which value growth used |
| `previous_value`, `current_value` | float \| null | |
| `growth_pct` | float \| null | `(cur − prev) / prev × 100`, 1 decimal |
| `text` | str | e.g. `"grown by 25% (span 100° → 125°)"` |

Previous defects without a current match are listed in `previous_only[]` at the top level of
`defects.json`, labelled `not_found` or `not_verified_this_run`.

## UnverifiedStretch

| Field | Type | Notes |
| --- | --- | --- |
| `from_m`, `to_m` | float | |
| `length_m` | float | |
| `cause` | `no_frames` / `too_dark` / `blurred` / `quality_unknown` / `pipe_center_not_found` / `no_distance` | dominant cause |
| `frame_count` | int | low-quality frames inside the stretch |

## PipeSummary

| Field | Type | Notes |
| --- | --- | --- |
| `pipe_id` | str | |
| `mode` | Mode | |
| `status` | Status | worst defect status by ladder; `escalate` if `unverified_share > 0.20` or any escalated defect and no urgent |
| `reason` | str | e.g. `"PLAN_REPAIR: D-002 circumferential crack spanning 100° ≥ 90° at 7.0 m"` |
| `defect_counts` | {status: int} | all five keys always present |
| `pipe_extent_m` | [float, float] \| null | |
| `verified_length_m`, `unverified_length_m` | float \| null | |
| `unverified_share` | float \| null | 0–1 |
| `unverified_stretches` | UnverifiedStretch[] | |
| `change_counts` | {label: int} \| null | |
| `frames_total`, `frames_usable` | int | |

## Config (from `config/thresholds.toml`)

Groups: `[quality]`, `[pipe_center]`, `[geometry]`, `[merge]`, `[coverage]`, `[rules]`,
`[compare]`, `[render]`. Each key is a number plus an `ASSUMPTION` / `SOURCE` comment. The loader
rejects unknown or missing keys, so the config is the single source of truth (Constitution III).
The full key list mirrors the values in [research.md](research.md) R5–R14.

## State flow

```text
Frame:        loaded → quality assessed → view/center detected
Observation:  decoded → measured (Geometry)
Defect:       created (still image) | merged (run) → compared (optional) → rated (status+reason)
Pipe:         coverage computed → summary built → written
```

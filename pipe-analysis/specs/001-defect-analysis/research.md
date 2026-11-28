# Research: Defect Analysis (Masks → Inspection Decision)

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-11-28

Each entry: Decision / Rationale / Alternatives considered. All numeric values below are
**starting values** for `config/thresholds.toml` and are the team's own assumptions
(Constitution III) unless stated otherwise.

---

## R1. Python version and environment

- **Decision**: Python 3.11 in a project-local virtualenv created with `uv`
  (`uv venv --python 3.11`). System Python on the dev machine is 3.15, so the venv is mandatory.
- **Rationale**: Constitution V pins 3.11; `uv` is already installed and creates the env in seconds.
  3.11 ships `tomllib` (needed for R4).
- **Alternatives**: conda env (heavier, slower); system 3.15 (violates the constitution, and
  opencv wheels may lag behind new Python releases).

## R2. Input format: COCO + run sidecar

- **Decision**: Two input files.
  1. `coco.json`: the model team's native COCO export (`images`, `annotations`, `categories`),
     with `score` on each annotation.
  2. `run.json` (optional): metadata COCO cannot carry: pipe id, diameter, inspection date, and
     per-image `timestamp_s`, `distance_m`, `distance_source`, optional `view`. Joined to COCO by
     `file_name`.
  - Without `run.json`, the module runs in **still-image mode** (User Story 1): every image is
    independent, there is no distance, merging or coverage, and pipe id is `"unknown"`.
- **Rationale**: Mitra already exports COCO, so no work is needed on the model side. Distance
  comes from a different person (Egor), so it lives in a separate file that can be produced
  independently.
- **Alternatives**: one custom combined JSON (forces the model team to change their export);
  adding extra fields into COCO `images` (works too, and the loader accepts the `run.json` fields
  directly on COCO images as a fallback).

## R3. Mask decoding

- **Decision**: Support COCO `segmentation` as polygons (list of `[x1,y1,x2,y2,...]`) and as
  **uncompressed** RLE (`counts` as a list of ints). Rasterise with `cv2.fillPoly`. For
  **compressed** RLE (`counts` as a string), stop with a clear message asking for polygon export.
  If one annotation contains several disconnected parts, split them into separate observations
  (connected components), which covers the "semantic mask" case from FR-002.
- **Rationale**: compressed RLE needs `pycocotools`, an extra C-extension dependency (against
  Constitution V). Mitra confirmed she can export other formats.
- **Alternatives**: add `pycocotools` (more setup risk); write our own compressed-RLE decoder
  (≈40 lines, kept as a fallback only if polygon export proves impossible).

## R4. Config file format

- **Decision**: `config/thresholds.toml`, read with stdlib `tomllib`. Every value has a comment
  `# ASSUMPTION: …` or `# SOURCE: …`. The loaded config is echoed into `defects.json` under
  `config_used` so every output records which thresholds produced it.
- **Rationale**: TOML supports comments (JSON does not), needs no dependency (YAML would need
  PyYAML), and is readable by non-programmers.
- **Alternatives**: YAML (extra dependency); a Python module (harder for the operator to edit
  safely); JSON (no comments, so assumptions could not be labelled inline).

## R5. Frame quality

- **Decision**: For each image:
  - mean grey level `< dark_mean` (40 of 255) → `too_dark`;
  - variance of the Laplacian on the image resized to 640 px wide `< blur_var` (60) →
    `blurred`;
  - image file missing or unreadable → quality `unknown`.
  - A frame is `usable` when none of these apply. Frames are flagged, never dropped
    (Constitution VI).
- **Rationale**: standard, cheap and explainable heuristics; resizing first makes the blur
  threshold independent of resolution.
- **Alternatives**: learned image-quality models (training is out of scope); no quality check
  (violates Constitution VI).

## R6. View type and pipe-center detection

- **Decision**: In a tunnel view the far end of the pipe is the darkest roughly-round blob near
  the middle of the image. Algorithm:
  1. Convert to greyscale, apply a heavy Gaussian blur (kernel ≈ 1/10 of the image width).
  2. Threshold at the darkest `center_dark_percentile` (5%) of pixels.
  3. Take the largest connected component and compute its centroid and area.
  - The view is **tunnel** when the blob exists, its centroid lies within the central 60% of the
    image, its area is between 0.2% and 15% of the image, and the mean brightness of a ring
    around it is at least `center_contrast` (25 grey levels) above the blob's mean.
  - Otherwise the view is **close-up**.
  - If `run.json` provides `view`, it overrides detection (`view_source: "input"`).
  - If `view` is `tunnel` but no valid blob is found, the reason is `pipe_center_not_found` and
    the frame's cracks are escalated (FR-016).
  - Image "up" = 12 o'clock (spec assumption).
- **Rationale**: dark vanishing point is the dominant cue in CCTV sewer footage; the method is
  deterministic, fast and has an interpretable failure mode.
- **Alternatives**: Hough circle fit on pipe joints (unreliable with debris and lighting);
  vanishing point from line detection (more code, fragile); always use the image center (hides
  errors, violates Constitution VI).

## R7. Clock position and angular span (tunnel view)

- **Decision**: For each mask pixel compute angle `θ = atan2(x − cx, −(y − cy))` in degrees,
  clockwise from 12 o'clock, in [0, 360).
  - **Span** = 360° − the largest gap between sorted pixel angles (handles wrap-around at
    12 o'clock).
  - **Clock position** = the circular midpoint of the covered arc, converted as
    `clock = θ / 30`, with 0 shown as 12, rounded to the nearest half hour.
  - Also report `clock_from` and `clock_to`.
- **Rationale**: the largest-gap method is exact for one connected arc and robust to wrap-around.
- **Alternatives**: mean angle (wrong for wide arcs); bounding box (wrong near 12 o'clock).

## R8. Orientation (tunnel view)

- **Decision**: Use polar extents relative to the pipe center.
  - Circumferential extent `C = span_rad × r_mean` (arc length in pixels).
  - Radial extent `L = r_p95 − r_p5` (spread of pixel distance from center).
  - Ratio `C / L ≥ 2.0` → **circumferential**; `≤ 0.5` → **longitudinal**; otherwise **mixed**.
  - In perspective, a crack along the pipe axis appears as a line pointing toward the vanishing
    point (radial); a ring crack appears as an arc around it.
  - For **close-up** views, report `image_orientation` (horizontal / vertical / diagonal, from
    the principal axis of the skeleton), and set pipe orientation to
    `"not available (close-up view)"`.
- **Rationale**: maps directly onto the perspective geometry and is explainable in one sentence.
- **Alternatives**: PCA in image space (not meaningful relative to the pipe axis); a learned
  classifier (out of scope).

## R9. Skeleton, length, width, branching

- **Decision**:
  - **Skeleton**: Zhang–Suen thinning, implemented in vectorised numpy (≈40 lines, unit-tested).
  - **Length (px)**: number of skeleton pixels, with diagonal steps weighted by √2.
  - **Width (px)**: `2 × distance-transform value` sampled at skeleton pixels
    (`cv2.distanceTransform`). Report median and max. Always labelled `approximate: true`.
  - **Relative width**: for tunnel views `width_px / r_mean` (fraction of the local pipe radius
    in the image); for close-ups `width_px / image_short_side`.
  - **Branching**: skeleton pixels with ≥ 3 skeleton neighbours are branch points; pixels with
    exactly 1 neighbour are endpoints. `arms = endpoints` (2 for a simple crack). Spurs shorter
    than `min_branch_px` (8 px) are pruned before counting.
  - **Cluster**: other cracks in the same frame whose masks come within `cluster_gap_rel` (5%)
    of the image short side of this crack. Report `cluster_size` (including this crack).
- **Rationale**: opencv's `ximgproc.thinning` needs `opencv-contrib-python`; our own thinning
  avoids the dependency and stays deterministic. The distance transform is the standard
  mask-width proxy.
- **Alternatives**: `opencv-contrib-python` (heavier, possible wheel conflict with `opencv-python`);
  scikit-image `skeletonize` (extra dependency).

## R10. Physical size (mm)

- **Decision**: only for tunnel views with known `diameter_mm`.
  - Circumferential length (mm) = `span_rad × diameter_mm / 2`.
  - Longitudinal length (mm) is available only for merged defects seen across frames:
    `(max distance − min distance where seen) × 1000`, labelled approximate.
  - Width in mm is **not** computed, because perspective makes the pixel-to-mm scale vary across
    the image. Only relative width is used, and this is stated as a limitation.
  - Close-ups: no mm at all.
- **Rationale**: honest. Only the measurements that geometry can support are reported
  (Constitution VI).
- **Alternatives**: assume a fixed camera field of view to get a mm-per-pixel scale (needs camera
  calibration we do not have).

## R11. Merging observations across frames

- **Decision**: Only when frames have distances (run mode).
  1. Process usable tunnel-view observations in order of distance.
  2. An observation joins an existing open defect if the distance gap is
     `≤ merge_distance_m` (0.5 m) **and** the clock arcs overlap by `≥ merge_min_overlap_deg`
     (10°, circular).
  3. Otherwise it starts a new defect.
  - Defect geometry is taken from the **best frame**: the usable observation with the largest
    mask area, i.e. where the crack is closest to the camera and seen most clearly.
  - **Defect distance** = distance of the best frame, labelled `distance_note: "camera position
    at best frame"`. The crack is really slightly ahead of the camera; this is listed as a
    limitation.
  - **Close-up observations in run mode are never merged.** Each becomes its own defect with
    the frame's distance and null clock fields, because there is no clock to match on.
  - Observations from low-quality frames are attached to the nearest matching defect but never
    used as the best frame.
  - IDs: `D-001`, `D-002`, … in order of distance.
- **Rationale**: simple, deterministic and explainable; the tolerance absorbs distance noise.
- **Alternatives**: optical-flow tracking (heavy; overlaps with Egor's camera tracking); a
  Hungarian assignment per frame pair (unnecessary at our scale).

## R12. Status rules

- **Decision**: Rules are evaluated independently, each proposes a level, and the defect gets the
  **maximum** proposed level. The reason lists the rule(s) that produced that maximum.
  - Ladder: `ok` < `monitor` < `plan_repair` < `urgent`.
  - `escalate` overrides the ladder whenever a hard escalation condition applies.
  - Starting thresholds (`config/thresholds.toml`):

| Rule id | Applies to | Condition | Level |
| --- | --- | --- | --- |
| `escalate_unknown_class` | all | class ≠ crack | escalate |
| `escalate_center` | tunnel | pipe center not found | escalate |
| `escalate_quality` | all | no usable observation (low-quality / unknown only) | escalate |
| `escalate_contradictory` | merged | observations differ by > 2 h on clock or > 2× on span | escalate |
| `span_monitor` | tunnel | span ≥ 30° | monitor |
| `span_repair` | tunnel | span ≥ 90° | plan_repair |
| `span_urgent` | tunnel | span ≥ 180° | urgent |
| `longitudinal` | tunnel | orientation = longitudinal | monitor (min) |
| `longitudinal_long` | tunnel | longitudinal and length ≥ 1000 mm (if known) | plan_repair |
| `width_monitor` | all | relative width ≥ 0.01 | monitor |
| `width_repair` | all | relative width ≥ 0.03 | plan_repair |
| `width_urgent` | all | relative width ≥ 0.06 | urgent |
| `branching_repair` | all | arms ≥ 3 | plan_repair |
| `cluster_repair` | all | cluster_size ≥ 3 | plan_repair |
| `cluster_urgent` | all | cluster_size ≥ 3 and any member's span ≥ 90° | urgent |
| `closeup_length_monitor` | close-up | skeleton length ≥ 25% of image diagonal | monitor |
| `growth_bump` | compared | growth ≥ 20% | +1 level (max urgent) |

  - **OK** (FR-013a): no ladder rule fires above `ok` **and** the defect has at least one
    usable observation. Reason template: `"hairline crack, span 12° < 30°, width 0.004 < 0.01,
    no branching — acceptable, no action"`.
  - Close-ups additionally append `"; position on pipe unknown (close-up view)"`.
  - Reason format: `"<LEVEL>: <rule text with value and threshold>[; <second rule>]"`, one line,
    at most 2 rules shown plus `"(+N more)"`.
  - Basis: the orientation, multiple-crack and width notions follow how sewer condition-coding
    systems (e.g. EN 13508-2, NASSCO PACP) distinguish longitudinal, circumferential and
    multiple cracks and fractures. The **numbers are ours** and are marked `# ASSUMPTION`.
- **Rationale**: max-of-rules is deterministic, easy to explain and easy to tune; it maps directly
  onto "the reason names the rule".
- **Alternatives**: weighted score (an unexplained score, against Constitution II); a decision
  tree (harder to keep in one flat config).

## R13. Coverage and unverified stretches

- **Decision**: Run mode only.
  - Each usable frame covers `[d, d + frame_coverage_m]` (0.5 m, an assumption about what a
    frame shows clearly ahead).
  - Pipe extent = `[min distance, max distance + frame_coverage_m]`, or `[0, pipe_length_m]`
    if `run.json` gives it.
  - Uncovered intervals longer than `min_gap_m` (0.2 m) become unverified stretches. Their cause
    is the dominant reason among frames in that interval (`too_dark`, `blurred`,
    `no_frames`, `quality_unknown`, `pipe_center_not_found`).
  - Pipe → `escalate` if the unverified share is `> unverified_escalate_share` (0.20,
    clarification Q4).
- **Rationale**: simple interval arithmetic that is fully explainable.
- **Alternatives**: per-frame field-of-view geometry (needs camera calibration).

## R14. Comparison with previous run

- **Decision**: The previous run is read from its own `defects.json`; `pipe_id` must match.
  - Matching uses the same rule as merging (distance ≤ 0.5 m, clock overlap ≥ 10°), with greedy
    nearest-first assignment.
  - Growth is measured on `length_mm` (circumferential or longitudinal, whichever both runs have),
    else on `span_deg`, else on skeleton length in px for close-ups. The measure used is named
    in the reason.
  - Labels:
    - `new`: no match;
    - `grown` with `growth_pct` when growth ≥ 10%;
    - `unchanged` when |growth| < 10%;
    - `shrunk` when growth ≤ −10%, flagged as a likely measurement difference;
    - for previous defects without a match: `not_found` if the location is verified in this
      run, else `not_verified_this_run`.
  - Growth ≥ 20% applies `growth_bump` (R12).
- **Rationale**: reuses the merge logic, is deterministic and covers every label in FR-018.
- **Alternatives**: image registration between runs (heavy, out of scope).

## R15. Outputs

- **Decision**: Everything goes into `out/<pipe_id>_<run_label>/`:
  - `defects.json` (output contract);
  - `unrolled.png` (run mode): x = metres, y = clock 12 → 12, defects drawn as bars spanning
    `clock_from`–`clock_to` at their distance, coloured by status; unverified stretches hatched
    grey; legend; title with pipe status;
  - `annotated/<image>.png`: pipe center, mask outline in status colour, clock label, short
    reason;
  - `summary.txt`: human-readable pipe summary and defect table.
  - Status colours: ok = green, monitor = yellow, plan_repair = orange, urgent = red,
    escalate = purple.
- **Rationale**: the UI uses JSON, the operator and judges see PNGs and text.
- **Alternatives**: an HTML report (the UI is out of scope).

## R16. Fake data

- **Decision**: `pipe_analysis.fake` generates synthetic tunnel images (640×480).
  - Image: radial brightness gradient with a dark center blob at a jittered position, plus
    noise.
  - Cracks are drawn as dark polylines: arcs for circumferential cracks, radial lines for
    longitudinal ones, a Y-shape for branching.
  - The COCO file is built from the crack masks with `cv2.findContours`.
  - Two runs of `PIPE-DEMO-01`:
    - **Run A (2025)**, 0–20 m, every 0.25 m: ok hairline at 3 m, circumferential 100° at 7 m
      (plan_repair), longitudinal at 12 m (monitor), crack at 16 m that will disappear.
    - **Run B (2026)**: the same cracks, with 7 m grown to 125° (grown about 25%, so bumped to
      urgent), 12 m unchanged, 16 m removed (not_found), a new branching crack at 10 m
      (plan_repair), and dark frames at 17–19 m (unverified, 10% of the pipe).
    - A third variant run C (dark frames at 5–10 m, 25% unverified) checks pipe-level escalation.
    - A close-up still image set (3 images) for still-image mode.
  - Each scenario writes `expected.json` (planted values with tolerances) used by integration
    tests (SC-002, SC-003).
- **Rationale**: known ground truth lets the whole pipeline be built and tested before real data
  arrives (Constitution I).
- **Alternatives**: hand-drawn PNGs (no exact ground truth, slow to produce).

## R17. Testing

- **Decision**: `pytest` as a **dev-only** dependency.
  - Unit tests per pure function (clock/span wrap-around, orientation, thinning, width, rules,
    merging, coverage, comparison).
  - Integration tests run the full pipeline on fake runs against `expected.json`.
  - Contract test validates `defects.json` against the documented schema with a small built-in
    validator (no `jsonschema` dependency).
- **Rationale**: pytest is the standard Python test runner and is not shipped at runtime.
- **Alternatives**: stdlib `unittest` (more boilerplate; acceptable fallback).

## R18. CLI

- **Decision**: `python -m pipe_analysis <command>` with three commands:
  - `analyze`;
  - `demo` (generate fakes, then analyse A, then B against A, then C);
  - `fake` (generate fake data only).
  - Uses stdlib `argparse`. Details are in [contracts/cli.md](contracts/cli.md).
- **Rationale**: one-command demo (Constitution VII), no dependencies.

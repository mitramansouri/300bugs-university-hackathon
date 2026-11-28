---

description: "Task list for 001-defect-analysis"
---

# Tasks: Defect Analysis (Masks → Inspection Decision)

**Input**: Design documents from `specs/001-defect-analysis/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. Constitution VII requires unit tests for the core rules (geometry,
severity, change detection, quality flags) on fake data. [quickstart.md](quickstart.md) defines
the scenarios V1–V12.

**Organization**: Tasks are grouped by user story. Each story is independently runnable and
extends the `demo` command, so a working end-to-end result exists after every phase
(Constitution I).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on unfinished tasks)
- **[Story]**: US1–US5 from [spec.md](spec.md)
- Paths are relative to `pipe-analysis/`. The package lives in `pipe_analysis/` (flat layout,
  see [plan.md](plan.md)).
- Thresholds referenced as `thresholds.<group>.<key>` live in `config/thresholds.toml`. Their
  starting values are in [research.md](research.md) R5–R14.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Skeleton, config and test runner. The `.venv` (Python 3.11) and
`requirements*.txt` already exist.

- [ ] T001 Create package skeleton: `pipe_analysis/__init__.py` (with `__version__ = "0.1.0"`),
  `pipe_analysis/__main__.py` (calls `cli.main()`), empty modules named in
  [plan.md](plan.md#source-code-pipe-analysis) plus `pipe_analysis/models.py`, and folders
  `tests/unit/`, `tests/integration/`, `tests/contract/`, `data/real/`
- [ ] T002 [P] Create `pytest.ini` (testpaths = tests, `-q`) and `tests/conftest.py` with fixtures:
  `config` (loads default thresholds) and `tmp_out` (temp output dir)
- [ ] T003 [P] Write `config/thresholds.toml` with groups `[quality]`, `[pipe_center]`,
  `[geometry]`, `[merge]`, `[coverage]`, `[rules]`, `[compare]` and `[render]`, using every value
  from research R5–R14 (e.g. `rules.span_monitor_deg = 30`,
  `coverage.unverified_escalate_share = 0.20`), plus `geometry.min_mask_px = 20` (ignore
  smaller masks). Must also include as explicit keys (no numbers hard-coded in code):
  - `pipe_center.blur_kernel_frac = 0.1`, `pipe_center.dark_percentile = 5`,
    `pipe_center.center_region_frac = 0.6`, `pipe_center.blob_area_min_frac = 0.002`,
    `pipe_center.blob_area_max_frac = 0.15`, `pipe_center.ring_contrast = 25`;
  - `rules.contradict_clock_h = 2.0`, `rules.contradict_span_ratio = 2.0` (research R12,
    `escalate_contradictory`);
  - `merge.distance_backwards_tol_m = 0.3` (research R11).
  Each line carries a `# ASSUMPTION: …` comment (Constitution III)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Data types, config loader, mask decoding, skeleton and fake-image primitives. All
stories need these.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [ ] T004 Implement dataclasses and enums in `pipe_analysis/models.py`:
  - enums `Status`, `ViewType`, `FrameQuality`, `Orientation`, `ChangeLabel` and `Mode`, exactly
    as listed in data-model.md "Enumerations";
  - the status ladder helper `max_level()` (data-model.md Status ladder, with `escalate` outside
    the ladder);
  - dataclasses `Run`, `Frame`, `Observation`, `Geometry`, `Defect`, `Change`,
    `UnverifiedStretch` and `PipeSummary`, with field names, units and nullability exactly as in
    data-model.md.
  - Enforce in `__post_init__`:
    - data-model.md `Defect.reason` (non-empty whenever `Defect.status` is set);
    - data-model.md `Defect.model_score_note` (constant);
    - data-model.md `Geometry.width_approximate` (always true);
    - data-model.md `Geometry.cluster_size` (≥ 1, includes self).
- [ ] T005 [P] Implement `pipe_analysis/config.py`:
  - `load_config(path) -> Config` using `tomllib`;
  - reject missing or unknown keys with a message naming the key;
  - `Config.as_dict()` for the `config_used` echo (research R4).
- [ ] T006 [P] Implement `pipe_analysis/masks.py`:
  - `decode_segmentation(seg, width, height) -> np.ndarray[bool]` for COCO polygons
    (`cv2.fillPoly`) and uncompressed RLE (column-major COCO order);
  - raise `CompressedRLEError` with the message "please export polygons" for string `counts`;
  - `split_components(mask, min_px)` returns separate crack masks (research R3).
- [ ] T007 [P] Implement `pipe_analysis/skeleton.py`:
  - vectorised Zhang–Suen `thin(mask)`;
  - `endpoints(skel)` and `branch_points(skel)` (8-neighbour counts);
  - `prune_spurs(skel, min_branch_px)`;
  - `skeleton_length(skel)` with √2 diagonal weighting (research R9).
- [ ] T008 [P] Implement fake-image primitives in `pipe_analysis/fake.py`:
  - `tunnel_image(w, h, center, seed)`: radial brightness gradient, dark far-end blob, noise;
  - `closeup_image(w, h, seed)`: textured wall, no dark blob;
  - `draw_arc_crack(img, mask, center, radius, clock_from, clock_to, width_px)`;
  - `draw_radial_crack(img, mask, center, clock, r_from, r_to, width_px)`;
  - `draw_branching_crack(...)` (Y-shape with 3 arms);
  - `mask_to_coco_polygons(mask)` (via `cv2.findContours`).
- [ ] T009 [P] Unit tests in `tests/unit/test_masks.py`: polygon round-trip
  (draw → polygons → decode, IoU > 0.9), uncompressed RLE decode, compressed RLE raises, and a
  two-piece mask is split into 2.
- [ ] T010 [P] Unit tests in `tests/unit/test_skeleton.py`: a straight line gives 2 endpoints and
  0 branch points with length ≈ the true length (± 5%); a Y-shape gives 3 endpoints and ≥ 1 branch
  point; spurs shorter than `min_branch_px` are pruned.
- [ ] T011 [P] Unit tests in `tests/unit/test_config.py`: the default file loads, a missing key
  raises, an unknown key raises.

**Checkpoint**: Foundation ready. `pytest tests/unit` passes for masks, skeleton and config.

---

## Phase 3: User Story 1 - Assess each crack in a single image (Priority: P1) 🎯 MVP

**Goal**: COCO + images (no `run.json`) → every crack gets clock / span / orientation (tunnel)
or "not available (close-up view)", size, width, branching, status and a one-line reason.
Outputs: `defects.json` (mode `still_images`), annotated images and `summary.txt`.

**Independent Test**: `python -m pipe_analysis demo` runs the stills scenario. Then
`pytest tests/integration/test_us1_stills.py` checks every planted crack against
`data/fake/stills/expected.json` (quickstart V1, V2, V3, V6, V10).

### Tests for User Story 1

- [ ] T012 [P] [US1] Unit tests in `tests/unit/test_geometry.py`, using synthetic masks from
  `fake.py`:
  - an arc 2→4 o'clock gives clock 3 ± 0.5 and span 60 ± 15°;
  - a span across 11→1 is handled through 12;
  - a radial crack is `longitudinal`, an arc is `circumferential`, a diagonal is `mixed`;
  - width_rel grows with drawn width;
  - a Y crack has arms = 3;
  - a cluster of 3 nearby cracks gives cluster_size = 3.
- [ ] T013 [P] [US1] Unit tests in `tests/unit/test_quality.py` and
  `tests/unit/test_pipe_center.py`:
  - a dark image gives `too_dark`, a blurred image gives `blurred`, a missing file gives
    `unknown`;
  - a tunnel image gives `tunnel` with the center within 10 px of the planted center;
  - a close-up gives `close_up`;
  - a `view` override from input gives `view_source = input`.
- [ ] T014 [P] [US1] Unit tests in `tests/unit/test_rules.py`, one per rule id in research R12:
  - each rule fires at its threshold and not below;
  - max-of-rules picks the highest level;
  - the OK reason contains "acceptable" (data-model.md `Defect.status` = `ok`, FR-013a);
  - a crack with only low-quality observations is never `ok` and becomes `escalate`;
  - a class ≠ crack becomes `escalate` with "unknown defect class";
  - observations disagreeing by > 2 h on clock become `escalate` with "measurements disagree";
  - a close-up reason ends with "position on pipe unknown (close-up view)".
- [ ] T015 [P] [US1] Contract test in `tests/contract/test_defects_schema.py`:
  - a small built-in validator checks `defects.json` against `contracts/defects.schema.json`:
    required keys, enums, `const`, `pattern`, `minLength`, nullable types;
  - every `reason` is non-empty;
  - no `model_score` value is printed with "%" in `summary.txt` (quickstart V5).

### Implementation for User Story 1

- [ ] T016 [US1] Implement COCO loading in `pipe_analysis/io_input.py`:
  - `load_coco(path)` validates the fields in `contracts/input-coco-profile.md` and collects
    **all** errors as `<file>: <json path>: <message>`;
  - `build_frames(coco, images_dir, run=None)` builds `Frame` + `Observation` lists:
    - data-model.md `Frame.image_path` is null if the image is not found;
    - data-model.md `Observation.model_score` is null if the score is missing;
    - multi-part annotations are split via `masks.split_components`;
  - mode `still_images` when `run` is None (data-model.md `Mode`);
  - a COCO file with zero images stops with "no frames in input" (exit 2).
- [ ] T017 [P] [US1] Implement `pipe_analysis/quality.py`: `assess_quality(image, cfg)` returns
  (data-model.md `Frame.quality`, `Frame.quality_reason`): dark mean and Laplacian variance on
  the image resized to 640 px wide, and `unknown` when the image is None (research R5).
- [ ] T018 [P] [US1] Implement `pipe_analysis/pipe_center.py`:
  - `detect_view(image, cfg, override=None)` returns (data-model.md `Frame.view`,
    `Frame.view_source`, `Frame.center_xy`, `Frame.center_note`), using the blur → darkest
    percentile → largest component → position/area/ring-contrast checks from research R6;
  - for an override of `tunnel` with no blob found, set
    `center_note = "pipe center not found: …"`.
- [ ] T019 [US1] Implement `pipe_analysis/geometry.py`: `measure(mask, frame, cfg, others)`
  returns `Geometry`.
  - **Tunnel view**:
    - clock and span via the largest-gap method (research R7) → data-model.md `Geometry.clock`,
      `Geometry.clock_from`, `Geometry.clock_to`, `Geometry.span_deg`;
    - orientation by arc/radial ratio (research R8) → data-model.md `Geometry.orientation`,
      `Geometry.radial_extent_px`, `Geometry.arc_extent_px`.
  - **Close-up**: those fields are null with notes "not available (close-up view)"
    (data-model.md `Geometry.orientation`).
  - **All views**:
    - `image_orientation`;
    - `length_px` / `length_rel` from the skeleton;
    - `width_px_median` / `width_px_max` / `width_rel` via `cv2.distanceTransform` on skeleton
      pixels (research R9);
    - `arms` / `branch_points`;
    - `cluster_size` from the `others` masks within `geometry.cluster_gap_rel`.
  - `length_mm` is the circumferential length from span and `Run.diameter_mm` when known, else
    null with data-model.md `Geometry.length_mm_note` (research R10).
- [ ] T020 [US1] Implement `pipe_analysis/rules.py`:
  - `rate(defect, cfg, change=None)` returns (data-model.md `Defect.status`, `Defect.reason`,
    `Defect.fired_rules`). It evaluates every rule id from the research R12 table except
    `growth_bump` (added in US4), takes the max level, and builds the one-line reason
    `"<LEVEL>: <rule text>[; <rule text>] (+N more)"`;
  - OK path per FR-013a;
  - escalate overrides, including `escalate_contradictory` (research R12): observations of one
    defect disagree on clock by > `rules.contradict_clock_h` or on span by a factor
    > `rules.contradict_span_ratio`; reason "measurements disagree between frames";
  - close-up suffix.
- [ ] T021 [US1] Implement still-image defect creation in `pipe_analysis/pipeline.py`:
  - `analyze(coco_path, images_dir, cfg, run_path=None, previous_path=None) -> Result`;
  - in still-image mode, each usable-or-not observation becomes its own `Defect`:
    - IDs `D-001…` in frame/annotation order (data-model.md `Defect.defect_id`);
    - data-model.md `Defect.distance_m` = null;
    - `distance_note = "no distance (still image)"`;
  - then rate each defect;
  - then build a minimal `PipeSummary`: data-model.md `PipeSummary.status` = worst by ladder,
    data-model.md `PipeSummary.defect_counts` with all five keys, coverage fields null.
- [ ] T022 [US1] Implement `pipe_analysis/io_output.py`: `write_defects_json(result, cfg, out_dir)`.
  - Keys and order per `contracts/defects.schema.json`: `schema_version` "1.0", `generated_by`,
    `mode`, `pipe`, `defects`, `frames`, `artifacts`, `limitations` (the 5 standard limitation
    strings from the contract example) and `config_used`.
  - Deterministic output: sorted keys inside objects, floats rounded to 3 decimals.
  - Refuse to write if any defect lacks a reason.
- [ ] T023 [P] [US1] Implement annotated frames and summary text in `pipe_analysis/render.py`:
  - `render_annotated(frame, defects, out_dir)` draws the pipe center cross, the mask outline in
    the status colour (research R15 palette), and a label `D-00x <STATUS> 3h 60°`;
  - `write_summary_txt(result, out_dir)` writes the pipe status + reason, then a table of
    defects (id, where, size, status, reason). The model score is labelled "model score (raw)".
- [ ] T024 [US1] Implement `pipe_analysis/cli.py`:
  - `analyze` subcommand per `contracts/cli.md` (exit 0 / 2 / 3, errors printed to stderr);
  - `fake` and `demo` subcommands, initially covering the stills scenario only.
- [ ] T025 [US1] Implement the stills scenario in `pipe_analysis/fake.py`:
  `make_stills(out_dir, seed)` writes `data/fake/stills/` with:
  - 4 tunnel images: hairline ok crack, 100° arc, radial longitudinal crack, Y-branching crack;
  - 3 close-ups: thin crack, wide crack, cluster of 3;
  - `coco.json`;
  - `expected.json` (planted clock, span, orientation, arms, expected status, with tolerances).
- [ ] T026 [US1] Integration test in `tests/integration/test_us1_stills.py`: run `analyze` on the
  stills scenario. Every expected crack is found with clock ± 0.5 h, span ± 15°, the expected
  orientation and status. Close-ups have null clock with the close-up note. The output passes
  the contract test validator.

**Checkpoint**: MVP. `python -m pipe_analysis demo` produces stills output. This is the version
to run on Mitra's ~20 real images (see T053).

---

## Phase 4: User Story 2 - Get a decision for every defect in one run (Priority: P2)

**Goal**: With `run.json` (distances), observations of the same crack across frames merge into
one defect with ID, best frame, distance and longitudinal length.

**Independent Test**: `pytest tests/integration/test_us2_run.py` on fake run A. Every planted
crack is exactly one defect, distance ± 0.5 m, clock ± 1 h (quickstart V4, SC-002).

### Tests for User Story 2

- [ ] T027 [P] [US2] Unit tests in `tests/unit/test_merge.py`:
  - 5 observations of the same arc 0.25 m apart give 1 defect;
  - 2 cracks at the same distance but at 3 h and 9 h give 2 defects;
  - wrap-around overlap (11–1 h vs 12–2 h) merges;
  - the best frame is the largest-area usable observation;
  - low-quality observations are attached but never chosen as best;
  - IDs are ordered by distance.
- [ ] T028 [P] [US2] Unit tests in `tests/unit/test_io_input_run.py`:
  - a valid run.json loads;
  - `distance_m: -1`, a missing `pipe_id`, or a COCO image without a run entry gives
    field-level errors (quickstart V11);
  - a null distance between two known frames is interpolated by timestamp with
    `distance_note = "interpolated"` (data-model.md `Frame.distance_m`).

### Implementation for User Story 2

- [ ] T029 [US2] Extend `pipe_analysis/io_input.py`:
  - `load_run(path)` validates against `contracts/run.schema.json` rules:
    - data-model.md `Run.pipe_id` (required in run mode);
    - data-model.md `Run.diameter_mm` (> 0);
    - data-model.md `Run.pipe_length_m` (> 0);
    - data-model.md `Run.frames` (≥ 1, unique `file_name`);
    - data-model.md `Frame.distance_m` (≥ 0 or null);
    - data-model.md `Frame.distance_source` (enum from `contracts/run.schema.json`, or null);
  - support the COCO-embedded fallback from `contracts/input-coco-profile.md`;
  - join by `file_name` and interpolate missing distances by `timestamp_s`;
  - edge case "distance goes backwards / jumps": when ordered by timestamp, a drop larger than
    `merge.distance_backwards_tol_m` adds a warning to `limitations` naming the frames; frames
    are still ordered by distance for location (spec Edge Cases).
- [ ] T030 [US2] Implement `pipe_analysis/merge.py`: `merge_observations(observations, frames, cfg)`
  returns `Defect[]`. Per research R11:
  - distance-ordered greedy matching using `merge.merge_distance_m` and
    `merge.merge_min_overlap_deg`;
  - best frame = the largest-area usable observation;
  - data-model.md `Defect.distance_m` = best-frame distance, with data-model.md
    `Defect.distance_note` = `"camera position at best frame (crack is slightly ahead)"`
    (or `"interpolated"` when the best frame's distance was interpolated);
  - close-up observations in run mode are **never merged**: each becomes its own defect with
    the frame's distance and clock fields null (research R11, U2);
  - `seen_from_m` / `seen_to_m`;
  - data-model.md `Defect.model_score` = max over observations;
  - longitudinal `length_mm` from the seen range when the orientation is longitudinal
    (research R10).
- [ ] T031 [US2] Extend `pipe_analysis/pipeline.py`: in run mode, use `merge_observations`
  instead of one defect per observation, and pass `Run.diameter_mm` to geometry.
- [ ] T032 [US2] Add `longitudinal_long` rule handling for merged `length_mm` in
  `pipe_analysis/rules.py`, plus a unit case in `tests/unit/test_rules.py`.
- [ ] T033 [US2] Implement fake run A in `pipe_analysis/fake.py`: `make_run(out_dir, "A", seed)`
  writes `data/fake/run_A/` with:
  - 0–20 m every 0.25 m, `PIPE-DEMO-01`, diameter 300 mm;
  - cracks: ok hairline at 3 m, 100° circumferential at 7 m, longitudinal at 12 m, crack at
    16 m. Each is visible in several consecutive frames, growing as the camera approaches;
  - `coco.json`, `run.json` and `expected.json` (research R16).
- [ ] T034 [US2] Extend the `demo` and `fake` commands in `pipe_analysis/cli.py` to generate and
  analyse run A.
- [ ] T035 [US2] Integration test in `tests/integration/test_us2_run.py`: run A gives exactly 4
  defects with distances and clocks within tolerance, plus the expected statuses (3 m `ok`,
  7 m `plan_repair`, 12 m `monitor`).

**Checkpoint**: US1 and US2 both work. The demo shows stills and run A.

---

## Phase 5: User Story 3 - Pipe-level summary and visual overview (Priority: P3)

**Goal**: Verified / unverified stretches, the pipe status with the 20% rule, and
`unrolled.png`.

**Independent Test**: `pytest tests/integration/test_us3_summary.py` on run C (25% dark gives
pipe `escalate`) and run A (pipe `plan_repair`). `unrolled.png` exists and shows the defects
(quickstart V7, V8, SC-005).

### Tests for User Story 3

- [ ] T036 [P] [US3] Unit tests in `tests/unit/test_coverage.py`:
  - continuous usable frames give 0 unverified;
  - a 2 m dark gap gives 1 stretch with cause `too_dark` (data-model.md
    `UnverifiedStretch.cause`);
  - a gap shorter than `coverage.min_gap_m` is ignored;
  - the share is computed against the pipe extent (data-model.md
    `PipeSummary.unverified_share` within 0–1).
- [ ] T037 [P] [US3] Unit tests in `tests/unit/test_summary.py`:
  - the worst ladder status wins;
  - `escalate` when the share is > 0.20;
  - urgent plus escalated defects gives `urgent` with the escalations mentioned in the reason
    (data-model.md `PipeSummary.status`);
  - `defect_counts` always has five keys.

### Implementation for User Story 3

- [ ] T038 [US3] Implement `pipe_analysis/coverage.py`:
  `compute_coverage(frames, run, cfg) -> (extent, verified_m, unverified_m, share, stretches)`
  per research R13. Each frame covers `coverage.frame_coverage_m`; the dominant cause comes from
  frame qualities, with `no_frames` / `no_distance` when applicable. Values per data-model.md
  `UnverifiedStretch.cause` (enum) and data-model.md `PipeSummary.unverified_share` (0–1).
- [ ] T039 [US3] Implement `pipe_analysis/summary.py`: `build_summary(defects, coverage, frames,
  cfg, change_counts=None) -> PipeSummary`.
  - Status rule as in data-model.md `PipeSummary.status`.
  - The reason names the driving defect(s) with distance, plus the unverified share when > 0
    (e.g. `"PLAN_REPAIR: D-002 circumferential crack spanning 100° ≥ 90° at 7.0 m"`).
- [ ] T040 [US3] Implement `render_unrolled(result, cfg, out_dir)` in `pipe_analysis/render.py`
  (matplotlib):
  - x axis = metres, y axis = clock 12 → 12 (top to bottom);
  - each tunnel defect drawn as a bar from `clock_from` to `clock_to` at `distance_m` (split in
    two when it wraps past 12), coloured by status, labelled with its ID;
  - unverified stretches hatched grey;
  - legend with all 5 statuses;
  - title with the pipe id and status;
  - close-up / no-distance defects listed in a side note, not plotted.
- [ ] T041 [US3] Wire coverage, summary and unrolled into `pipe_analysis/pipeline.py` and
  `pipe_analysis/io_output.py`: `pipe` block fields, `artifacts.unrolled_png`, and stretches in
  `summary.txt`.
- [ ] T042 [US3] Add fake run C to `pipe_analysis/fake.py`: same as A, but with dark frames at
  5–10 m (≈ 25% unverified). Extend `demo` in `pipe_analysis/cli.py` to analyse C.
- [ ] T043 [US3] Integration test in `tests/integration/test_us3_summary.py`:
  - run A pipe status is `plan_repair` with a reason naming D at 7 m;
  - run C pipe status is `escalate` with a reason containing "unverified" and "> 20%";
  - the dark stretch is listed and no defect inside it is `ok`;
  - `unrolled.png` exists and is non-empty.

**Checkpoint**: US1–US3 work. The demo produces pipe maps.

---

## Phase 6: User Story 4 - What changed since the previous inspection (Priority: P4)

**Goal**: `--previous defects.json` labels each defect new / grown X% / unchanged / shrunk,
lists previous-only defects as not_found / not_verified_this_run, and bumps the status on growth
≥ 20%.

**Independent Test**: `pytest tests/integration/test_us4_compare.py` on run B vs run A, checking
all labels and growth ± 5 pp (quickstart V9, SC-003).

### Tests for User Story 4

- [ ] T044 [P] [US4] Unit tests in `tests/unit/test_compare.py`:
  - a matched defect with +25% gives `grown` and growth_pct 25 ± 0.1;
  - +5% gives `unchanged`;
  - −15% gives `shrunk`;
  - unmatched current gives `new`;
  - unmatched previous in a verified area gives `not_found`, and in an unverified stretch gives
    `not_verified_this_run`;
  - the measure falls back from `length_mm` to `span_deg` to `length_px` (data-model.md
    `Change.label`, `Change.measure`, `Change.growth_pct`);
  - a different `pipe_id` raises.
- [ ] T045 [P] [US4] Unit case in `tests/unit/test_rules.py`: `growth_bump` raises
  `plan_repair` to `urgent`, and the reason mentions "grown 25% ≥ 20%". Growth on an `urgent`
  defect stays `urgent`.

### Implementation for User Story 4

- [ ] T046 [US4] Implement `pipe_analysis/compare.py`:
  - `load_previous(path)` checks the `schema_version` major and `pipe_id` (exit code 3 path);
  - `compare(current, previous, stretches, cfg)` returns (per-defect data-model.md
    `Defect.change`, `previous_only[]`, `change_counts`), per research R14, reusing the
    merge-style match: distance tolerance plus circular clock overlap, greedy nearest-first;
  - fields per data-model.md `Change.label` (ChangeLabel enum), data-model.md `Change.measure`
    (`length_mm` → `span_deg` → `length_px` fallback) and data-model.md `Change.growth_pct`
    (1 decimal).
- [ ] T047 [US4] Add the `growth_bump` rule to `pipe_analysis/rules.py`: +1 ladder level when
  `change.growth_pct ≥ rules.growth_bump_pct`, capped at `urgent`, and appended to
  `fired_rules` and the reason.
- [ ] T048 [US4] Wire comparison into `pipe_analysis/pipeline.py`, **before** rating
  (plan.md Pipeline Flow).
  - Add `previous_run_label`, `previous_only` and `pipe.change_counts` in
    `pipe_analysis/io_output.py`.
  - Add a "Changes since <label>" section in `summary.txt`.
  - Add change markers (new = ★, grown = ↑) on `unrolled.png` in `pipe_analysis/render.py`.
- [ ] T049 [US4] Add fake run B to `pipe_analysis/fake.py`:
  - 7 m arc grown to 125°;
  - 12 m unchanged;
  - 16 m removed;
  - new branching crack at 10 m;
  - dark frames at 17–19 m.
  - Extend `demo` in `pipe_analysis/cli.py` to analyse B with `--previous` = A's
    `defects.json`.
- [ ] T050 [US4] Integration test in `tests/integration/test_us4_compare.py`:
  - B vs A: 7 m `grown` ≈ 25% → `urgent`;
  - 10 m `new` → `plan_repair`;
  - 12 m `unchanged`;
  - 16 m in `previous_only` as `not_found`;
  - pipe status `urgent`;
  - change_counts correct.

**Checkpoint**: The full demo matches quickstart §1.

---

## Phase 7: User Story 5 - Same command on real model output (Priority: P5)

**Goal**: Mitra's real COCO + images (and later Egor's distances) run without manual edits.
Problems are flagged, not crashed on.

**Independent Test**: `python -m pipe_analysis analyze --coco data/real/coco.json --images
data/real/images` exits 0 and the output passes the contract test (quickstart §4).

- [ ] T051 [P] [US5] Add a robustness test in `tests/integration/test_us5_robustness.py`:
  - images of different sizes, an image with zero annotations, a missing image file
    (→ `quality: unknown`), an annotation with a non-crack category (→ `escalate`), a score
    missing, a degenerate polygon (< 3 points → skipped with a warning in `limitations`);
  - the run completes with exit 0.
- [ ] T052 [US5] Harden `pipe_analysis/io_input.py` and `pipe_analysis/geometry.py` for the
  cases in T051:
  - skip tiny masks below `geometry.min_mask_px`;
  - guard against an empty skeleton;
  - when sizes differ, the COCO `width` / `height` must match the image size, otherwise raise an
    error.
- [ ] T053 [US5] Copy the model team's sample output to `data/real/` (`coco.json`, `images/`).
  Run `analyze` in still-image mode, review the annotated images, and record the findings
  (center detection hits/misses, view types) in `data/real/NOTES.md`. This covers SC-007 for
  still images only; run mode on real data follows once a real `run.json` (distances) exists.
- [ ] T054 [US5] Tune `config/thresholds.toml` (`pipe_center.*`, `quality.*` only) against the
  `data/real/NOTES.md` findings, keep the `# ASSUMPTION` comments updated, and re-run
  `pytest` so the fake scenarios still pass.

**Checkpoint**: Real data is processed. Ready for the demo.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [ ] T055 [P] Determinism test in `tests/integration/test_determinism.py`: running `analyze`
  twice on run B gives byte-identical `defects.json` (quickstart V12, Constitution III).
- [ ] T056 [P] Performance check in `tests/integration/test_demo_timing.py`: the full `demo`
  finishes in < 60 s (SC-001), marked `@pytest.mark.slow`.
- [ ] T057 [P] Write `pipe-analysis/README.md`: what it does (3 lines), setup (venv), the
  `demo` command, how to run on real data, where the thresholds live, and links to
  `specs/001-defect-analysis/contracts/README.md`.
- [ ] T058 Run the full [quickstart.md](quickstart.md) validation (V1–V12) and fix any gaps.
  Check that `summary.txt` reads clearly to a non-expert (SC-006).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: depends on Setup and blocks all stories.
- **US1 (Phase 3)**: depends on Foundational. It is the MVP and the base for everything after.
- **US2 (Phase 4)**: depends on US1 (geometry, rules, pipeline, output).
- **US3 (Phase 5)**: depends on US2 (distances, merged defects).
- **US4 (Phase 6)**: depends on US2 (merged defects). It needs US3's unverified stretches for
  `not_verified_this_run`, so do it after US3.
- **US5 (Phase 7)**: T053 can start right after US1 (still images). T051, T052 and T054 come
  after US1; real run-mode data waits for Egor's distances.
- **Polish (Phase 8)**: after the desired stories.

Stories are sequential by design: each extends the same pipeline, and one developer works on
it. This follows the user's chosen priority order (spec.md).

### Within Each Story

Tests → core functions → pipeline/output wiring → fake scenario → integration test. The `demo`
command is extended in every story, so it always runs end-to-end.

### Parallel Opportunities

- Phase 1: T002 ∥ T003.
- Phase 2: T005 ∥ T006 ∥ T007 ∥ T008, then T009 ∥ T010 ∥ T011.
- US1: T012 ∥ T013 ∥ T014 ∥ T015 (tests), then T017 ∥ T018 (quality / center are independent),
  and T023 ∥ T022 once the pipeline result shape exists.
- US2: T027 ∥ T028.
- US3: T036 ∥ T037.
- US4: T044 ∥ T045.
- Polish: T055 ∥ T056 ∥ T057.

## Parallel Example: User Story 1

```text
# Tests first, all independent files:
T012 tests/unit/test_geometry.py
T013 tests/unit/test_quality.py + tests/unit/test_pipe_center.py
T014 tests/unit/test_rules.py
T015 tests/contract/test_defects_schema.py

# Then the independent stage modules:
T017 pipe_analysis/quality.py
T018 pipe_analysis/pipe_center.py
```

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 + Phase 2 (≈ 3 h).
2. Phase 3 / US1 (≈ 5 h): **stop and validate** on fake stills, then immediately on Mitra's
   real images (T053). This alone answers the challenge: "which crack needs repair and why".

### Incremental Delivery (≈ 20 h budget)

| Block | Phases | Result you can show |
| --- | --- | --- |
| ~3 h | Setup + Foundational | tests green, fake images render |
| ~5 h | US1 | per-crack decisions on fake + real still images |
| ~3 h | US2 | defect register from a run |
| ~3 h | US3 | pipe map + pipe status with unverified areas |
| ~3 h | US4 | changes since last inspection |
| ~2 h | US5 + Polish | real-data robustness, README, timing |

If time runs out, cut from the bottom (US4 → US3). The demo still works at every checkpoint
(Constitution I).

## Notes

- [P] = different files, no dependency on unfinished tasks.
- Commit after each task or logical group. Keep `python -m pipe_analysis demo` green after every
  commit (constitution Development Workflow).
- Thresholds go **only** in `config/thresholds.toml`, never in code.

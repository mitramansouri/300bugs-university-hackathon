---

description: "Lean task list for 001-defect-analysis: a working demo prototype in 3 implementation rounds"
---

# Tasks: Defect Analysis (Masks → Inspection Decision), DEMO-FIRST

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/)

## Demo focus (decided 2026-11-28)

The pitch is 3 minutes, so we show **two scenarios**. Everything not needed for them is in
"Later (if time)" at the bottom.

1. **Scenario A, "Pipe report" (main).** Fake pipe `PIPE-DEMO-01`, run 2026 vs run 2025.
   - One command produces `unrolled.png` (pipe map: metres × clock, cracks coloured by status)
     and `summary.txt`.
   - The map shows:
     - a hairline crack **OK** ("acceptable, no action");
     - a crack **grown 25% → URGENT**;
     - a **new** branching crack (plan repair);
     - a dark stretch marked **unverified**.
   - The pipe status comes with a one-line reason.
2. **Scenario B, "Real crack".** Mitra's real images (COCO).
   - Annotated frames show each crack outlined in its status colour, with clock position and a
     one-line reason.

**Rule for implementation**: make it work end-to-end first, keep it simple, and do not
over-engineer. Edge cases are acceptable unless they break these two scenarios. Thresholds still
go only in `config/thresholds.toml` (Constitution III).

**Tests**: minimal.
- A few unit tests for geometry and rules.
- One integration test checks that Scenario A produces the planted results.

## Format: `[ID] [P?] [Story] Description`

- Paths are relative to `pipe-analysis/`.
- The package is `pipe_analysis/` (flat layout).
- Run with `.venv/bin/python -m pipe_analysis …`.

---

## Round 1: Walking skeleton (everything end-to-end, simplest version)

**Goal**: `python -m pipe_analysis demo` generates fake runs A and B, analyses them, and writes
`defects.json`, `summary.txt` and a basic `unrolled.png`. The output can be crude, but the whole
chain must work (Constitution I).

### Phase 1: Setup

- [X] T001 Create the package skeleton.
  - `pipe_analysis/__init__.py` with `__version__ = "0.1.0"`.
  - `pipe_analysis/__main__.py`, which calls `cli.main()`.
  - Empty modules: `cli.py`, `config.py`, `models.py`, `io_input.py`, `masks.py`, `quality.py`,
    `pipe_center.py`, `geometry.py`, `merge.py`, `rules.py`, `coverage.py`, `compare.py`,
    `summary.py`, `render.py`, `io_output.py`, `pipeline.py`, `fake.py`.
  - Folders `tests/` and `data/real/`.
  - `pytest.ini`.
- [X] T002 [P] Write `config/thresholds.toml`.
  - Use the groups and starting values from research R5–R14.
  - Every line carries a `# ASSUMPTION` comment.
  - It must contain at least:
    - `[quality]`: `dark_mean = 40`, `blur_var = 60`;
    - `[pipe_center]`: `blur_kernel_frac = 0.1`, `dark_percentile = 5`,
      `center_region_frac = 0.6`, `blob_area_min_frac = 0.002`, `blob_area_max_frac = 0.15`,
      `ring_contrast = 25`;
    - `[merge]`: `merge_distance_m = 0.5`, `merge_max_center_gap_deg = 30`;
    - `[coverage]`: `frame_coverage_m = 0.5`, `min_gap_m = 0.2`,
      `unverified_escalate_share = 0.20`;
    - `[rules]`: `span_monitor_deg = 30`, `span_repair_deg = 90`, `span_urgent_deg = 180`,
      `width_monitor = 0.01`, `width_repair = 0.03`, `width_urgent = 0.06`,
      `branch_arms_repair = 3`, `cluster_repair = 3`, `growth_bump_pct = 20`,
      `closeup_length_monitor = 0.25`;
    - `[compare]`: `unchanged_pct = 10`;
    - `[geometry]`: `min_mask_px = 20`, `cluster_gap_rel = 0.05`, `min_branch_px = 8`.

### Phase 2: Core (simple versions)

- [X] T003 [US1] Implement `pipe_analysis/models.py` and `pipe_analysis/config.py`.
  - Dataclasses and enums with the field names from data-model.md (`Frame`, `Observation`,
    `Geometry`, `Defect`, `Change`, `UnverifiedStretch` and `PipeSummary`; `Status` and the
    others). Keep validation light.
  - Status ladder helper per data-model.md `Defect.status`: `ok < monitor < plan_repair <
    urgent`, with `escalate` separate.
  - `load_config()` via `tomllib`.
- [X] T004 [P] [US1] Implement the fake data generator in `pipe_analysis/fake.py`.
  - **Image style**: synthetic 640×480 tunnel images, i.e. a radial brightness gradient with a
    dark far-end blob near the centre (slightly jittered), plus noise.
  - **Crack shapes**: arc crack (circumferential), radial crack (longitudinal) and Y crack
    (branching), each drawn as dark lines, with mask → COCO polygons via `cv2.findContours`.
  - **Run A (2025)**: `PIPE-DEMO-01`, diameter 300 mm, frames every 0.25 m over 0–20 m.
    - hairline arc 15° at 3 m (→ ok);
    - arc 100° at 7 m (→ plan_repair);
    - radial crack at 12 m (→ monitor);
    - arc 60° at 16 m.
  - **Run B (2026)**: same pipe.
    - 7 m arc grown to 125° (≈ +25%);
    - 12 m unchanged;
    - 16 m removed;
    - new Y crack at 10 m;
    - frames at 17–19 m made dark (mean < 40).
  - A crack is visible on ~4 consecutive frames before its distance and grows as the camera
    approaches. Draw it larger on closer frames.
  - Write `data/fake/run_A/` and `run_B/`, each with `images/*.png`, `coco.json` and `run.json`
    (format: `contracts/run.schema.json`).
- [X] T005 [P] [US1] Implement `pipe_analysis/masks.py`: COCO polygon → binary mask
  (`cv2.fillPoly`). Skip polygons with < 3 points and record a warning. Compressed RLE gives a
  clear error asking for polygons.
- [X] T006 [US1] Implement input loading in `pipe_analysis/io_input.py`.
  - Load `coco.json` and, optionally, `run.json`, joined by `file_name`.
  - Mode `run` if `run.json` is given, else `still_images`.
  - Missing required fields → clear message and exit 2.
- [X] T007 [P] [US1] Implement `pipe_analysis/quality.py` and `pipe_analysis/pipe_center.py`.
  - **Quality**: `too_dark` / `blurred` / `unknown` / `usable` (research R5).
  - **Pipe centre**: blur, then take the darkest-percentile blob, and check its position, area
    and ring contrast (research R6).
  - **View type**:
    - `tunnel` if the blob is found;
    - `close_up` only if there is no dark blob **and** brightness is roughly uniform (no radial
      gradient);
    - otherwise `unknown`.
  - In run mode a frame is expected to be `tunnel`, so a missing centre gives `unknown`, never
    `close_up` (Codex #2).
- [X] T008 [US1] Implement `pipe_analysis/geometry.py` with simple measurements.
  - **Tunnel only**:
    - clock and span by the largest-angular-gap method (research R7, wrap-around safe);
    - orientation by arc vs radial extent (research R8).
  - **All views**:
    - width via `cv2.distanceTransform` (median and max ×2, labelled approximate), then
      `width_rel`;
    - length ≈ skeleton length; a simple Zhang–Suen thinning is fine (≤ 40 lines);
    - arms = skeleton endpoints;
    - cluster_size = cracks in the same frame within `cluster_gap_rel`.
  - `length_mm` = span × diameter / 2 for tunnel views when the diameter is known.
- [X] T009 [US1] Implement `pipe_analysis/rules.py`.
  - Max-of-rules over the research R12 table: span, longitudinal, width, branching, cluster,
    close-up length.
  - **OK**: no rule fires and the crack is seen on a usable frame. Reason:
    `"OK: hairline crack, span 15° < 30°, … — acceptable, no action"`.
  - **Escalate** when:
    - the class ≠ crack;
    - the view is `unknown`;
    - the crack is seen only on low-quality frames.
  - The reason is one line: `"PLAN_REPAIR: circumferential crack spanning 100° ≥ 90°"`. Append
    `"; position on pipe unknown (close-up view)"` for close-ups.

### Phase 3: Glue + output

- [X] T010 [US1] Implement `pipe_analysis/pipeline.py`, wiring load → quality/view →
  geometry → defects → rules → summary → outputs.
  - In still-image mode, one defect per observation.
  - In run mode, for now, one defect per observation **until T013** replaces this with merging.
- [X] T011 [US1] Implement output.
  - `pipe_analysis/io_output.py` writes `defects.json` per `contracts/defects.schema.json`:
    `schema_version` "1.0", the `pipe` block, `defects`, `frames`, `limitations` and
    `config_used`. `model_score_note` = "raw model score, not a probability".
  - `pipe_analysis/render.py` → `write_summary_txt()` writes the pipe status + reason, then one
    line per defect (id, metres, clock, size, status, reason).
- [X] T012 [US1] Implement `pipe_analysis/cli.py` with three commands.
  - `analyze`: `--coco`, `--images`, `--run`, `--previous`, `--out`, as in `contracts/cli.md`.
  - `fake`: writes `data/fake/`.
  - `demo`: runs `fake`, then `analyze` on A, then `analyze` on B with `--previous` A's
    `defects.json`. It prints the pipe status and the output paths.

**Checkpoint R1**: `.venv/bin/python -m pipe_analysis demo` runs without errors and writes the
outputs. The results can be rough.

---

## Round 2: Make Scenario A correct and visual

**Goal**: one crack is one defect; there is coverage and change detection; and the map looks
good enough for the pitch.

- [X] T013 [US2] Implement `pipe_analysis/merge.py` and use it in run mode.
  - Process observations in distance order.
  - An observation joins a defect if the distance gap is ≤ `merge_distance_m` **and** either
    (a) the clock arcs overlap or (b) the circular distance between the arc centres is
    ≤ `merge_max_center_gap_deg`. Rule (b) keeps narrow and longitudinal cracks together
    (Codex #1).
  - Best frame = the largest-area usable observation.
  - If a defect has **only** low-quality observations, it still becomes a defect, with the
    largest one as best frame, and is escalated with "seen only on low-quality frames"
    (Codex #6).
  - Close-up observations are not merged.
  - Distance = best frame distance (data-model.md `Defect.distance_note`).
  - IDs are `D-001…` by distance.
- [X] T014 [US3] Implement `pipe_analysis/coverage.py` and `pipe_analysis/summary.py`.
  - **Coverage**:
    - each usable frame covers `[d, d + frame_coverage_m]`;
    - the pipe runs from 0 m to the last frame (or `pipe_length_m`);
    - unverified length is the exact sum of all gaps, but only gaps ≥ `min_gap_m` are listed
      as stretches (Codex #3);
    - a stretch's cause comes from the frame qualities inside it.
  - **Summary**:
    - the worst status wins;
    - `escalate` if the unverified share is > 20%;
    - the reason names the driving defect and the unverified share
      (data-model.md `PipeSummary.status`).
- [X] T015 [US4] Implement `pipe_analysis/compare.py` and the growth bump in
  `pipe_analysis/rules.py`.
  - **Matching**: match current defects to the previous `defects.json` with the same rule as
    merging.
  - **Labels**: `new` / `grown` / `unchanged` / `shrunk`, plus `not_found` for previous-only
    defects inside verified coverage, otherwise `not_verified_this_run`
    (data-model.md `Change.label`).
  - **Growth measure**: `span_deg` or circumferential `length_mm` only (data-model.md
    `Change.measure`). Growth ≥ `growth_bump_pct` raises the status by 1 level (capped at
    urgent), and only when the previous value is > 0 (Codex #5).
  - **Excluded from comparison**:
    - close-ups get the text "not compared (close-up)";
    - longitudinal cracks are not bumped by growth.
  - Comparison runs **before** rating.
- [X] T016 [US3] Implement `render_unrolled()` in `pipe_analysis/render.py` (matplotlib).
  - **Axes**: x = metres, y = clock 12 → 12.
  - **Defects**:
    - each defect is a thick coloured bar from `clock_from` to `clock_to` at its distance;
    - it is labelled `D-00x`;
    - colours: ok green, monitor yellow, plan_repair orange, urgent red, escalate purple.
  - **Changes**: change markers (★ new, ↑ grown) and previous-only defects as grey ✕.
  - **Unverified stretches**: grey hatched.
  - **Labels**: a legend, and a title with the pipe id and status + a short reason.
  - Output: `unrolled.png`.
- [X] T017 [P] [US1] Implement `render_annotated()` in `pipe_analysis/render.py` for each
  defect's best frame.
  - Draw the mask outline in the status colour and a cross at the pipe centre.
  - Add a label `D-00x STATUS 3h 100°` and the short reason at the bottom.
  - Output: `annotated/<frame>.png`.
- [X] T018 [US1] Write minimal tests.
  - `tests/test_geometry.py`:
    - an arc 2→4 h gives clock 3 ± 0.5 and span 60 ± 15;
    - wrap-around across 12;
    - radial → longitudinal, arc → circumferential.
  - `tests/test_rules.py`:
    - a 100° arc gives plan_repair;
    - a 15° hairline gives ok with "acceptable";
    - an unknown view gives escalate.
  - `tests/test_demo.py` (Scenario A):
    - run B vs A gives 7 m `grown` → `urgent`, 10 m `new`, 12 m `unchanged`, 16 m `not_found`
      and 3 m `ok`;
    - there is an unverified stretch at ~17–19 m;
    - `unrolled.png` exists.

**Checkpoint R2**: Scenario A works and `unrolled.png` is ready to put on a slide.

---

## Round 3: Real data + demo polish

**Goal**: Scenario B on Mitra's images; final visuals.

- [X] T019 [US5] Put Mitra's images + COCO into `data/real/` (her `dataset/test/` with
  `_annotations.coco.json` works; ground truth without a score is fine). Run
  `analyze --coco … --images …` in still-image mode and fix whatever crashes.
- [X] T020 [US5] Look at `data/real` annotated outputs and tune `[pipe_center]` / `[quality]`
  in `config/thresholds.toml` until tunnel / close-up detection is reasonable on the real
  images. Note what works and what doesn't in `data/real/NOTES.md`; these notes are pitch
  material for "honest limits".
- [X] T021 [P] Add a `demo` printout and write `README.md`.
  - The `demo` printout is a short human-readable story: pipe status, the worst crack, what
    changed, and the paths to the images.
  - `pipe-analysis/README.md`: what it does in 3 lines, setup, `demo`, real-data command, and
    where the thresholds live.
- [X] T022 Final check: run `pytest` and `python -m pipe_analysis demo` from clean
  (`rm -rf data/fake out`), then open `unrolled.png` and the annotated frames and confirm that
  both demo scenarios look right.

**Checkpoint R3**: both scenarios are demo-ready.

---

## Later (if time), not needed for the demo

- [ ] T023 [US2] Run on a short real video clip: Mitra runs the model on extracted frames, and
  distances are entered by hand from the CCTV counter into `run.json` (Codex #7).
- [ ] T024 Write the JSON Schema for COCO input (`contracts/coco.schema.json`) and the full
  field-level validation with all errors listed (FR-003, Codex #8).
- [ ] T025 Add the `escalate_contradictory` rule: observations disagree > 2 h on clock or > 2×
  on span (FR-016).
- [ ] T026 Edge cases:
  - distance going backwards → warning;
  - interpolation of missing distances;
  - an empty COCO file gives a clear error;
  - uncompressed RLE support.
- [ ] T027 Run C (> 20% unverified → pipe escalate), a still close-up fake set, a determinism
  test, and a timing test.
- [ ] T028 Make longitudinal length from the merged distance range (approximate, never used for
  the growth bump).

---

## Dependencies & Execution Order

- **Round 1** (T001 → T012): T002, T004, T005 and T007 can be done in parallel after T001;
  T003 comes before T006–T011. **The demo must run at the end of Round 1.**
- **Round 2** (T013 → T018): T013 before T014 and T015; T016 needs T014 and T015; T017 and
  T018 can come at any point in the round.
- **Round 3** (T019 → T022): T019 needs Mitra's data; it can start right after Round 1 if her
  data arrives early.
- **Later**: only after Checkpoint R3.

## Implementation Strategy

One `/speckit-implement` call per round:

1. `/speckit-implement Round 1` gives a running end-to-end demo with rough output.
2. `/speckit-implement Round 2` makes Scenario A correct and gives a pitch-ready pipe map.
3. `/speckit-implement Round 3` adds the real images and the polish.

Commit after each round. If time runs out after Round 2, Scenario A alone is a complete pitch.

---

## Phase 4: Convergence

Gaps found by `/speckit-converge` on 2026-11-28 that are not already covered by T023–T028.

- [ ] T029 Split each decoded mask into connected regions (one Observation per region, ids `<ann>#<k>`, regions < `min_mask_px` dropped) in `pipe_analysis/masks.py` / `pipe_analysis/pipeline.py` so one combined mask per frame becomes separate cracks per FR-002 (missing)
- [ ] T030 Add unit tests for quality flags (`tests/test_quality.py`: dark, blurred, missing image → unknown) and change detection (`tests/test_compare.py`: new / grown / unchanged / shrunk / not_found / not_verified_this_run on hand-built defects) per Constitution VII (partial)
- [ ] T031 Document the `--coarse-masks` flag, `[rules] use_width_rules` / `use_branching_rules` and `[classes] crack_names` in `specs/001-defect-analysis/contracts/cli.md` and `contracts/README.md`, noting why they exist (hand-drawn Roboflow polygons, see `data/real/NOTES.md`) per plan: contracts (unrequested)
- [ ] T032 Move the 0.05 m "whole pipe verified" cut-off in `pipe_analysis/summary.py` `coverage_text()` into `config/thresholds.toml` (reuse `[coverage] min_gap_m` or add a labelled key) per Constitution III / FR-015 (contradicts)
- [ ] T033 Prefer `length_mm` over `span_deg` as the growth measure when both are available in `pipe_analysis/compare.py` `growth_measure()` per FR-019 (contradicts)
- [ ] T034 Add a distance-source limitation (built from the run's `distance_source` values, e.g. "distances are synthetic") and drop the hard-coded "~20 labelled images" line in favour of a neutral dataset-size note in `pipe_analysis/io_output.py` per FR-023 (partial)
- [ ] T035 Write `expected.json` (planted defects, statuses, change labels, unverified stretch) next to each fake run in `pipe_analysis/fake.py` and make `tests/test_demo.py` compare against it per FR-025 (partial)
- [ ] T036 Make the escalate reason for tunnel frames without a centre read "pipe center uncertain (<detector note>)" in `pipe_analysis/rules.py` `_escalations()` per US1/AC4 (partial)

Added after `/speckit-analyze` and `/code-review medium` (2026-11-28):

- [ ] T037 CRITICAL: Write `specs/001-defect-analysis/contracts/coco.schema.json` (the schema part of T024; full error listing can stay in T024) per Constitution IV (missing)
- [ ] T038 Implement the `escalate_contradictory` rule now (T025 pulled forward: clock disagreement > configured hours or span ratio > configured factor → escalate) per FR-016 / Constitution VI (missing)
- [ ] T039 Write down in spec FR-020 and data-model.md `PipeSummary.status` that an urgent defect wins over > 20% unverified, with the unverified share in the reason (as `summary.py` does now); align T015's measure list with data-model.md `Change.measure` (`length_px` = report only, no bump); fix data-model.md Config groups (`[classes]`, no `[render]`); update spec Assumptions to the 593-frame Roboflow set per analyze I1/I2/F1/F2 (partial)
- [ ] T040 Validate data-model.md `Run.diameter_mm` and `Run.pipe_length_m` (number > 0), `Run.frames` (≥ 1), `Frame.distance_m` (number, not bool, ≥ 0) and `Frame.distance_source` (enum) in `pipe_analysis/io_input.py`, with exit 2 per FR-003 (partial)
- [ ] T041 Exit 2 with `<file>: <message>` instead of a traceback for a missing or invalid `--config` (FileNotFoundError, TOMLDecodeError), a COCO or previous file whose top level is not an object, and `MaskError`, in `pipe_analysis/config.py`, `io_input.py` and `cli.py` per contracts/cli.md (contradicts)
- [ ] T042 Label tunnel defects without a distance "not compared (no distance)" instead of `new` in `pipe_analysis/compare.py` per FR-018 (contradicts)
- [ ] T043 When the image size differs from COCO width/height, scale the detected `center_xy` into COCO coordinates before `geometry.measure` in `pipe_analysis/pipeline.py` per FR-009 (contradicts)
- [ ] T044 Give each annotated PNG a unique name built from the full sanitised `frame_id` in `pipe_analysis/render.py` `render_annotated()` per FR-012 `annotated_image` (contradicts)
- [ ] T045 Stop double-counting corner pixels in skeleton length: count a diagonal link only when neither shared orthogonal neighbour is set, in `pipe_analysis/geometry.py` `skeleton_stats()`, with a unit test on an L-shape and a diagonal line, per FR-011b / R9 (contradicts)
- [ ] T046 Fix the review nits: warn on and ignore `--previous` in still-image mode (`pipeline.py`); with `use_width_rules = false`, write "small cracks" rather than "hairline" in the pipe-OK reason (`summary.py`); in the annotated footer, add "(+N more, see summary.txt)" when reasons are cut (`render.py`); align `contracts/cli.md` `demo` with the 2-scenario demo per contracts/cli.md (partial)

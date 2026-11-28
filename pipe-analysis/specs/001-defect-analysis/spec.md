# Feature Specification: Defect Analysis (Masks → Inspection Decision)

**Feature Branch**: `001-defect-analysis`

**Created**: 2026-11-28

**Status**: Draft

**Input**: User description: "Build the analysis module that converts segmentation output into an
inspection decision. Input: a JSON run (pipe id, diameter if known, frames with timestamp, distance
in meters from robot odometry or OCR of the on-screen counter, and crack masks as polygons with
class and score). The module must: merge observations of the same crack across frames into one
defect with an ID and a best frame; locate each defect: distance along the pipe and clock position
around the circumference (camera roughly on the pipe axis; estimate the pipe center per frame);
measure each defect: angular span, longitudinal vs circumferential orientation, and length in mm
when calibration is available; assign a status (OK / monitor / plan repair / urgent / escalate)
with a one-line reason; compare with a previous run of the same pipe: new, grown by X%, unchanged,
not found; produce a pipe summary and an unrolled pipe view image (meters x clock angle, defects
colored by status); output defects.json for the UI. Out of scope: model training, robot control,
UI. Success: one command on two fake runs produces correct defects, statuses and changes; then the
same on real model output."

## Clarifications

### Session 2026-11-28

- Q: Do the model team's labelled images look down the pipe (tunnel view) or are they close-ups
  of the wall? → A: Mixed. Final demo videos are expected to be tunnel views, but the current
  labelled images mix both; view type must be handled per image.
- Q: Which crack features raise the status? → A: Size (angular span / length) + orientation
  (longitudinal / circumferential / mixed) + width (opening, relative) + branching / multiple
  nearby cracks.
- Q: Can a detected crack be "OK"? → A: Yes — a small, narrow, non-branching crack seen on a
  good-quality frame is "OK" with an explanation (not every crack needs repair).
- Q: What share of unverified pipe length makes the whole pipe "escalate to specialist"? →
  A: 20% (a single configurable value, labelled as our assumption).

## User Scenarios & Testing *(mandatory)*

The user is a pipe-inspection operator (contractor or utility staff) who is **not** a certified
inspector. They have just driven a camera through a pipe and the segmentation model has produced
masks. They need to know, per defect and per pipe, what to do next and why.

### User Story 1 - Assess each crack in a single image (Priority: P1)

The operator gives the module individual frames with crack masks (no distance along the pipe
needed). For every crack in every image they get: clock position, angular span, orientation
(longitudinal / circumferential / mixed), size, a status and a one-line reason. This works today
on the model team's labelled still images, before any video or distance data exists.

**Why this priority**: Deciding which crack needs repair is the core expert judgement the
challenge asks to replace, and it depends only on the image and the mask. Everything else (merging
across frames, pipe map, comparison) builds on these per-crack measurements.

**Independent Test**: Run the command on a folder of images with COCO crack annotations (fake or
the model team's real ones); every crack gets measurements, a status and a reason, and an
annotated image shows the pipe center, clock position and status per crack.

**Acceptance Scenarios**:

1. **Given** a synthetic image with a crack drawn from 2 to 4 o'clock, **When** assessed,
   **Then** the reported clock position is 3 o'clock (± 1 hour) and the span is 60° (± 15°).
2. **Given** a crack running radially toward the image center, **When** assessed, **Then** it is
   classified as longitudinal; a crack following a ring around the center is circumferential.
3. **Given** a crack whose span exceeds the configured "plan repair" span, **When** assessed,
   **Then** the status is "plan repair" and the reason quotes the span and the threshold.
4. **Given** an image where the pipe center cannot be found, **When** assessed, **Then** every
   crack in it is "escalate to specialist" with reason "pipe center uncertain".
5. **Given** any crack, **When** shown, **Then** the model score is labelled as a raw model score,
   never as a probability.
6. **Given** a close-up image of the wall with a crack, **When** assessed, **Then** clock
   position is "not available (close-up view)", the crack still gets size, status and reason, and
   the reason says its position on the pipe is unknown.

**Note**: Distance along the pipe (meters) is produced by another team member and arrives later
as an input field; until then this story runs without it.

---

### User Story 2 - Get a decision for every defect in one run (Priority: P2)

The operator runs one command on a single inspection run. They receive a list of defects, each
with an ID, where it is (meters along the pipe, clock position), how big it is, a status
(OK / monitor / plan repair / urgent / escalate to specialist) and a one-line reason that names
the measured values and the rule that produced the status.

**Why this priority**: This is the core value: turning raw masks into an actionable, explained
decision. Without it nothing else matters.

**Independent Test**: Run the command on a fake run with known, hand-placed cracks; check that the
expected number of defects appears with the expected locations, sizes, statuses and reasons.

**Acceptance Scenarios**:

1. **Given** a fake run where one crack is visible in 5 consecutive frames, **When** the operator
   runs the analysis, **Then** exactly one defect is reported (not five), with one best frame.
2. **Given** a fake run with a crack at 3 o'clock around 12.4 m, **When** analysed, **Then** the
   defect is located at 12.4 m (± distance tolerance) and at the 3 o'clock position (± 1 hour).
3. **Given** a defect whose measurements exceed the "plan repair" rule, **When** analysed,
   **Then** its status is "plan repair" and the reason states the measured value and threshold
   (e.g. "circumferential crack spanning 95° > 90° threshold").
4. **Given** any defect, **When** its status is shown, **Then** the model score is shown only as a
   raw model score, never as a probability or percentage confidence.

---

### User Story 3 - Get a pipe-level summary and visual overview (Priority: P3)

The operator sees one overall pipe status with a reason, counts of defects per status, the parts
of the pipe that were not verified, and an unrolled image of the pipe wall (meters along the pipe
× clock angle) with defects drawn and colored by status.

**Why this priority**: The operator and their manager decide per pipe (dig / reline / leave), and
the unrolled view lets a non-expert see at a glance where problems cluster.

**Independent Test**: Run on a fake run with defects of mixed statuses and a gap in coverage;
check the summary status equals the worst defect status, counts are correct, the gap is listed as
unverified, and the image shows each defect at its location in the correct color.

**Acceptance Scenarios**:

1. **Given** defects with statuses monitor, plan repair and OK, **When** the summary is produced,
   **Then** the pipe status is "plan repair" with a reason naming the driving defect(s).
2. **Given** a stretch of pipe with no usable frames (missing or low-quality), **When** the
   summary is produced, **Then** that stretch is listed as "unverified" with its start/end meters
   and the cause, and is never counted as OK.
3. **Given** a completed analysis, **When** the operator opens the unrolled image, **Then** each
   defect appears at its distance and clock angle, colored by status, with a legend, and
   unverified stretches are visually marked.

---

### User Story 4 - See what changed since the previous inspection (Priority: P4)

The operator provides the current run and the previous run of the same pipe. Each defect is
labelled new, grown by X%, unchanged, or (for old defects) not found, and the pipe summary states
how many defects changed.

**Why this priority**: Growth over time is a key signal for urgency, but it needs two runs and
depends on stories 1–2 working first.

**Independent Test**: Run on two fake runs of the same pipe where one crack is unchanged, one
grows by a known amount, one is new and one disappears; check all four labels and the growth
percentage.

**Acceptance Scenarios**:

1. **Given** a crack 0.31 m long previously and 0.42 m now at the same location, **When**
   compared, **Then** it is labelled "grown by 35%" and the reason quotes both values.
2. **Given** a defect in the current run with no counterpart in the previous run, **When**
   compared, **Then** it is labelled "new".
3. **Given** a defect in the previous run with no counterpart now, located in a stretch that was
   verified in the current run, **When** compared, **Then** it is labelled "not found".
4. **Given** a previous defect whose location falls in a stretch that is unverified in the current
   run, **When** compared, **Then** it is labelled "not verified this run", not "not found".
5. **Given** a defect that has grown beyond the growth threshold, **When** its status is
   assigned, **Then** the status is raised (e.g. monitor → plan repair) and the reason mentions
   the growth.

---

### User Story 5 - Same command works on real model output (Priority: P5)

After the fake runs pass, the operator runs the same command on a run produced by the teammate's
segmentation model from real footage (robot camera or public CCTV with distance overlay).

**Why this priority**: Proves the pipeline is not just a toy, but depends on real model output
being available.

**Independent Test**: Run on one real run file; the command completes, produces all outputs, and
flags frames/stretches it could not assess instead of failing.

**Acceptance Scenarios**:

1. **Given** a real run file matching the input contract, **When** the command runs, **Then** all
   outputs are produced without manual edits.
2. **Given** a real run file that does not match the input contract, **When** the command runs,
   **Then** it stops with a clear message naming the missing or invalid field.

---

### Edge Cases

- A frame with no masks: counts as coverage (verified, nothing found) only if the frame is not
  low-quality.
- Missing distance on some frames: distance is interpolated from neighbouring frames by timestamp
  and the defect reason notes "distance interpolated"; if it cannot be interpolated the frames are
  treated as unverified.
- Distance goes backwards (robot reverses) or jumps: frames are ordered by distance for location;
  inconsistent jumps are flagged.
- Pipe center cannot be estimated for a frame that should be a tunnel view: any defect relying
  only on such frames gets status "escalate to specialist" with the reason "pipe center
  uncertain".
- Close-up image of the wall (no tunnel visible): the crack is assessed on its shape only; clock
  position and pipe-relative orientation are "not available (close-up view)".
- Pipe diameter unknown: lengths in mm are omitted (shown as "not available – no calibration"),
  angular span and orientation are still reported; size rules that require mm are skipped and
  this is stated in the reason.
- A crack wraps across 12 o'clock (e.g. 11 → 1 o'clock): span and clock position are computed
  correctly across the wrap.
- A mask class the module does not know: the defect gets "escalate to specialist" with reason
  "unknown defect class".
- Two cracks close together in the same frame: kept as separate defects unless they overlap.
- Previous run of a different pipe id: comparison is refused with a clear message.
- An empty run (no frames): command stops with a clear message.

## Requirements *(mandatory)*

### Functional Requirements

#### Input

- **FR-001**: System MUST accept one inspection run as the model's COCO file (frames + crack
  masks) plus an optional run metadata file with pipe id, pipe diameter (optional), and per frame:
  file name, timestamp, distance in meters (optional) with its source (camera tracking, manual
  reading, counter OCR, synthetic).
- **FR-002**: System MUST accept the segmentation output in COCO annotation format (the model
  team's native export): one annotation per detected crack region with polygon (or RLE)
  segmentation, category, and a raw model score, linked to an image by image id / file name.
  Per-frame metadata not present in COCO (timestamp, distance and its source, pipe id, diameter)
  MUST be supplied alongside it as part of the run. If the output turns out to be one combined
  region per frame instead of one per crack, the system MUST split it into separate connected
  regions before analysis.
- **FR-002a**: The only defect class in scope is "crack". Any other class MUST be reported with
  status "escalate to specialist" and reason "unknown defect class".
- **FR-002b**: Detections below the model's own confidence cut-off (set by the model team;
  0.3–0.5 at the time of writing) are assumed to be already removed; the system MUST NOT re-interpret the score as a
  probability.
- **FR-003**: System MUST validate the input against the published input contract and stop with a
  message naming each missing or invalid field.
- **FR-004**: System MUST optionally accept a previous run's output of the same pipe for
  comparison.

#### Frame quality and coverage

- **FR-005**: System MUST mark each frame as usable or low-quality, with a reason (e.g. too dark,
  blurred), measured from the frame image referenced by
  the run. If a frame image is missing, its quality MUST be reported as "unknown", not "usable".
  A missing pipe center or distance is reported separately (center note / unverified stretch
  cause), not as image quality.
- **FR-006**: System MUST compute which stretches of the pipe (in meters) are covered by usable
  frames and report all other stretches as "unverified" with start, end and cause.

#### Defects

- **FR-007**: System MUST merge observations of the same crack across frames into one defect with
  a stable ID, using closeness in distance along the pipe and overlap in clock position.
- **FR-008**: System MUST choose one best frame per defect (the usable frame where the defect is
  seen most clearly) and report its frame id.
- **FR-009**: System MUST estimate the pipe center per frame and convert each mask into a clock
  position (1–12 o'clock, 12 = pipe top) and an angular span in degrees.
- **FR-009a**: System MUST determine each frame's view type: "tunnel" (looking along the pipe,
  pipe center visible), "close-up" (wall fills the image, no pipe center), or "unknown". The view
  type MAY be supplied in the input; otherwise it is detected. Clock position, angular span and
  pipe-relative orientation are computed only for tunnel views. For close-up and unknown views
  these fields MUST be reported as "not available (close-up view)" / "not available (view
  unknown)", the crack is still measured in image terms (length and width relative to the image,
  branching), and its status reason MUST state that position on the pipe is unknown.
- **FR-010**: System MUST classify each defect's orientation as longitudinal (along the pipe),
  circumferential (around the pipe), or mixed.
- **FR-011**: System MUST report defect length in mm when pipe diameter is known, and state that
  it is not available otherwise.
- **FR-011a**: System MUST estimate each crack's width (opening) from the mask as a relative
  measure (pixels and, for tunnel views, fraction of pipe radius; mm only when calibration allows)
  and MUST label it as approximate.
- **FR-011b**: System MUST detect branching (one crack splitting into several arms) and clusters
  (several cracks within a configured distance of each other in the same frame) and report the
  number of arms / cracks involved.
- **FR-012**: System MUST report for each defect: ID, class, distance (m), clock position, angular
  span, orientation, length (mm or not available), width (approximate), branching / cluster info,
  number of frames observed, best frame, raw model score (labelled as such), status, and reason.

#### Status rules

- **FR-013**: System MUST assign each defect exactly one status from: OK, monitor, plan repair,
  urgent, escalate to specialist — using deterministic rules based on four feature groups:
  size (angular span / length), orientation (longitudinal / circumferential / mixed), width
  (relative opening), and branching / clustering. Each rule raises the status to a given level;
  the final status is the highest level reached, and the reason names the rule(s) that set it.
- **FR-013a**: A detected crack MUST receive "OK" when it is below all size, width and branching
  thresholds and is seen on at least one good-quality frame; the reason MUST say why it is
  acceptable (e.g. "hairline crack, span 12° < 30°, no branching — acceptable, no action"). A
  crack seen only on low-quality or unknown-quality frames MUST NOT be "OK".
- **FR-014**: Every status MUST have a one-line, human-readable reason that names the measured
  value(s) and the rule/threshold applied.
- **FR-015**: All thresholds used by the rules MUST be defined in one configuration file and each
  MUST be marked as the team's own assumption unless it cites a real standard.
- **FR-016**: System MUST assign "escalate to specialist" whenever the defect cannot be assessed
  reliably (unknown class, uncertain pipe center, only low-quality observations, or
  contradictory measurements — observations of the same defect differing by more than a
  configured clock distance or span ratio).
- **FR-017**: Growth since the previous inspection beyond a configured threshold MUST raise the
  status by at least one level, and the reason MUST say so.

#### Comparison with previous run

- **FR-018**: System MUST match current defects to previous defects of the same pipe by location
  (distance tolerance and clock overlap) and label each as: new, grown by X%, unchanged, shrunk
  (likely a measurement difference), not found, or not verified this run.
- **FR-019**: Growth MUST be computed on length in mm when available, otherwise on angular span,
  and the reason MUST state which measure was used.

#### Pipe summary and outputs

- **FR-020**: System MUST produce a pipe summary: pipe id, overall status (= worst defect status,
  or "escalate to specialist" if more than 20% of the pipe length is unverified — configurable,
  labelled as our assumption; an escalated defect makes the pipe "escalate to specialist" unless
  another defect is "urgent", in which case the pipe is "urgent" and the reason mentions the
  escalation), reason, defect counts per status,
  verified vs unverified length, list of unverified stretches, and change counts vs previous run.
- **FR-021**: System MUST produce an unrolled pipe-wall image: horizontal axis = meters along the
  pipe, vertical axis = clock position; defects drawn at their location and colored by status;
  unverified stretches shaded; legend included.
- **FR-022**: System MUST write a `defects.json` output (defects + pipe summary + contract version)
  conforming to a published output contract for the UI team.
- **FR-023**: System MUST state known limitations in the output (assumed thresholds, small
  dataset, distance source uncertainty).
- **FR-024**: A single command MUST run the whole analysis on a given run (and optional previous
  run) and produce all outputs.
- **FR-025**: The project MUST include at least two fake runs of the same pipe (earlier and later)
  with known expected results, so the whole pipeline can be checked without real model output.

### Key Entities *(include if feature involves data)*

- **Run**: one pass of the camera through one pipe. Pipe id, diameter (optional), date, list of
  frames, source (robot / CCTV).
- **Frame**: one analysed video frame. Frame id, timestamp, distance (m) and its source, quality
  flag + reason, estimated pipe center, list of masks.
- **Mask (observation)**: one detected region in one frame. Polygon, class, raw model score.
- **Defect**: one physical crack, merged from one or more observations. ID, class, location
  (distance, clock), angular span, orientation, length (optional), best frame, observation count,
  status, reason, change vs previous.
- **Unverified stretch**: a section of pipe without usable frames. Start m, end m, cause.
- **Pipe summary**: overall status and reason, counts, coverage, unverified stretches, changes.
- **Rule configuration**: the set of thresholds and their "own assumption" notes.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the two fake runs, one command produces all outputs (defect list, pipe summary,
  unrolled image) in under 1 minute on a laptop.
- **SC-002**: On the fake runs, 100% of hand-placed cracks are reported as exactly one defect each,
  with distance within ±0.5 m and clock position within ±1 hour of the planted value.
- **SC-003**: On the fake runs, 100% of defects get the expected status and the expected change
  label (new / grown / unchanged / not found), and reported growth is within ±5 percentage points
  of the planted growth.
- **SC-004**: 100% of defect and pipe statuses carry a reason that names at least one measured
  value and one threshold or rule; no output shows a model score as a probability.
- **SC-005**: 100% of pipe length is accounted for as either verified or unverified; no unverified
  stretch is reported as OK.
- **SC-006**: A person who is not a pipe inspector can read the summary and unrolled image and
  correctly state the pipe status and the location of the worst defect in under 2 minutes.
- **SC-007**: The same command runs on at least one real model-output run without manual edits to
  the run file (assuming it matches the input contract).

## Assumptions

- The camera is roughly on the pipe axis and the image "up" corresponds to the pipe top
  (12 o'clock); the robot does not roll significantly. If footage is rotated, clock positions will
  be shifted and this is stated as a limitation.
- Distance per frame is provided in the input by another team member (method still open: manual
  reading of the CCTV counter, OCR, or a ready-made map). There is no robot odometry. Until it
  exists, runs use fake distances. This module does not perform OCR itself.
- The model team's labelled data are individual still images (COCO), not video; per-image
  assessment (User Story 1) uses them directly, while stories 2–4 run on fake runs until frames
  from real video with distances are available.
- "Calibration available" means the pipe's internal diameter is known; lengths in mm are derived
  from it. Longitudinal length is estimated from the distance range over which the crack is seen.
- Not every video frame is sent; frames may be sampled (e.g. a few per second).
- The previous run is supplied as this module's own earlier output (`defects.json`) for the same
  pipe id.
- Initial status thresholds (angular span, length, growth %, distance tolerance) are the team's own
  assumptions, chosen to give sensible results on the fake data, and will be listed in the config.
- Status levels are ordered: OK < monitor < plan repair < urgent; "escalate to specialist" is a
  separate outcome meaning "the system cannot decide".
- Out of scope: model training, robot control, the UI, OCR of the on-screen counter, certified
  grading according to formal inspection standards.

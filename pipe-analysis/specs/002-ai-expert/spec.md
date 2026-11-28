# Feature Specification: AI Expert (Second Opinion, Chat, AI Pipe Centre)

**Feature Branch**: `002-ai-expert`

**Created**: 2026-11-28

**Status**: Draft

**Input**: User description: "AI expert layer for pipe inspection (second opinion + chat + AI pipe-centre),
built on top of feature 001-defect-analysis. The deterministic rule engine of 001 stays the
decision-maker; AI output is an additional, clearly labelled field ('AI second opinion — not a
decision'), never shown as a probability, and 'cannot tell' is a valid answer. (1) Second opinion for
escalated and borderline defects from a vision model given a case file. (2) Chat 'expert on call'
that answers only from the analysis via tools, including what-if re-rating. (3) AI pipe centre for
frames where the centre was not found, re-rated and marked provisional. Honest evaluation of AI
centre and class agreement. Everything lives in the team's single shared UI; this feature exposes a
machine-readable interface the UI teammate integrates. AI responses cached for repeatable demos.
Out of scope: replacing rule statuses with AI, model training, building the UI, OCR."

## Context

Feature 001 turns crack masks into a register of defects with a deterministic status and a
one-line reason. Some defects cannot be decided by the rules ("escalate to specialist"). On the
real Roboflow frames this happens mostly because the pipe centre was not found (168 of 593
frames). Other defects sit right at a threshold. The operator is not a certified inspector and has
nobody to ask. This feature gives them an AI expert to ask first: it looks at the frame, gives a
labelled second opinion, and can discuss the defect or the whole pipe. It never overrides the rule
decision.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Second opinion on an escalated or borderline defect (Priority: P1)

The operator opens a defect that the rules escalated, or one whose value sits close to a threshold.
Next to the rule status they see an AI second opinion with:

- a verdict (agree / disagree / cannot tell);
- the status the AI would suggest, if any;
- what the AI sees in the image (crack, joint, root, debris, deposit, other);
- its visual findings;
- why it disagrees, if it does;
- concrete checks for a human.

The opinion is clearly labelled "AI second opinion — not a decision".

**Why this priority**: This is the core idea. It gives the operator an expert to consult before
calling a human specialist, and it is the smallest slice that shows value on the demo.

**Independent Test**: Run the analysis on the fake runs and on the real Roboflow frames, then request
second opinions. Every escalated and borderline defect has an opinion with all fields filled (or
explicitly empty), and the rule status and reason are byte-identical to the run without AI.

**Acceptance Scenarios**:

1. **Given** an escalated defect, **When** second opinions are requested, **Then** it receives an
   opinion with a verdict, a suggested status or "none", a seen class, findings, and at least one
   human check; its rule status and reason are unchanged.
2. **Given** a defect whose measured span is within the borderline band of a threshold (e.g. 85°
   against a 90° threshold), **When** second opinions run with default settings, **Then** it receives
   an opinion; a defect far from every threshold does not, unless requested explicitly.
3. **Given** any opinion, **When** it is shown, **Then** it carries the label "AI second opinion — not
   a decision", names the AI model used, and contains no probability or percentage confidence.
4. **Given** a frame where the AI cannot see the defect clearly, **When** it answers, **Then** the
   verdict is "cannot tell" with the reason, and this is reported as a normal result, not an error.
5. **Given** no AI access (no credentials or no network), **When** the analysis runs, **Then** all
   outputs of feature 001 are produced unchanged and every opinion field reads "not requested" or
   `AI unavailable: <reason>`.
6. **Given** a completed set of opinions, **When** the pipe summary is produced, **Then** it states how
   many opinions agree, disagree, or cannot tell, and lists the defects where the AI disagrees.

---

### User Story 2 - Discuss a defect or the pipe with the AI expert (Priority: P2)

From the shared UI the operator opens a conversation, either about one defect ("discuss escalation
D-004") or about the whole inspection. They can ask, for example:

- "What is the worst defect and why?"
- "What changed since last year?"
- "Which parts of the pipe were not checked?"
- "What happens if the repair threshold is 130° instead of 90°?"

The AI answers from the analysis results only. It looks at frames when needed and cites defect IDs
for every claim. For what-if questions it uses the rule engine to re-rate the defects and reports
exactly which statuses would change. It reminds the operator that thresholds are the team's
assumptions.

**Why this priority**: The conversation turns the register into something a non-expert can
interrogate. It is the most impressive part of the demo, but it needs the opinions (US1) and the
analysis data to be useful.

**Independent Test**: On fake run B (compared with run A), ask the two reference questions.

1. "What is the worst defect and why?" The answer names D-002 (7 m, grown 25%, urgent) and quotes
   the rule and threshold.
2. "What if the repair span threshold were 130°?" The answer lists the defects whose status changes,
   and this matches a direct re-rating with that threshold.

**Acceptance Scenarios**:

1. **Given** an analysed run, **When** the operator asks "what is the worst defect and why", **Then**
   the answer names the defect ID, its location and status, and the rule and threshold that set it,
   with all numbers matching the analysis output.
2. **Given** a what-if question that changes one or more thresholds, **When** the AI answers,
   **Then**:
   - the listed status changes are identical to a deterministic re-rating with those thresholds;
   - the stored analysis and the configuration on disk are not modified.
3. **Given** a conversation about one defect, **When** the operator asks about the image, **Then** the
   AI looks at the defect's frame and the UI receives a reference to that frame so it can display it.
4. **Given** a question the analysis cannot answer (e.g. about a pipe that was not analysed, or a
   measurement that does not exist), **When** asked, **Then** the AI says it does not have that
   information instead of inventing a value.
5. **Given** any answer, **When** it is shown, **Then** the UI can show the steps the AI took (which
   data it looked up) alongside the text, and the answer appears progressively rather than after
   a long silence.

---

### User Story 3 - Recover "pipe centre not found" frames with an AI-suggested centre (Priority: P3)

For frames where the pipe centre was not found, the AI is asked what kind of view the frame is
(tunnel, wall close-up, manhole entrance, other) and, for tunnel views, where the pipe axis is. The
crack is then re-measured with that centre (clock position, span, orientation) and re-rated by the
same rules.

The result is marked provisional. The position source is "AI-suggested", and the reason says
"position from AI-suggested pipe centre — confirm". The original escalation remains visible in the
history.

**Why this priority**: It attacks the biggest real-data weakness from 001 (28% of real frames
escalated for this reason). It depends on US1's case-file machinery and must be evaluated honestly
before it is trusted.

**Independent Test**: Run on the real Roboflow frames. The number of "pipe centre not found"
escalations drops. Every re-rated defect is marked provisional with the AI source. An evaluation
report states the AI centre error against the built-in detector and the AI class agreement against
human labels.

**Acceptance Scenarios**:

1. **Given** a frame where the centre was not found and the AI identifies a tunnel view with an axis
   point, **When** re-rating runs, **Then** its defects get clock position, span, orientation and a
   status from the rules, all marked provisional with source "AI-suggested", and the reason ends
   with "position from AI-suggested pipe centre — confirm".
2. **Given** a frame the AI identifies as a wall close-up, **When** re-rating runs, **Then** the
   defects are treated as close-up views (no clock position) and the reason says so.
3. **Given** the AI answers "cannot tell" or proposes a point outside the image, **When** re-rating
   runs, **Then** the defect stays escalated with its original reason plus "AI could not locate the
   pipe centre".
4. **Given** the real frames where the built-in detector did find the centre, **When** the evaluation
   runs, **Then** a report gives the AI centre error distribution (median and 90th percentile, in
   pixels and as a share of image size) and the number of frames evaluated.
5. **Given** the real frames with human class labels, **When** the evaluation runs, **Then** the
   report gives how often the AI's seen class matches the human label, per class, with counts.

---

### Edge Cases

- **AI service down, slow, or rate-limited partway through a batch.** Finished opinions are kept.
  The rest are marked `AI unavailable: <reason>`. The analysis never fails because of the AI.
- **AI returns malformed or incomplete output.** It is rejected and recorded as "AI unavailable:
  invalid response". Nothing partial is presented as an opinion.
- **AI suggests a status outside the five allowed values, or a class outside the list.** The value is
  rejected and recorded as "other / none", with the raw text kept for the record.
- **Same case file requested again.** The stored answer is reused, so demo reruns give identical
  output. Changing the frame, the measurements or the thresholds produces a new case file and a
  new answer.
- **Defect without an image** (frame missing). No opinion is requested. The record says "no image to
  review".
- **Very many escalations** (e.g. 168 real frames). A configurable upper limit per run applies.
  Defects beyond the limit are marked "not requested (limit reached)", and the summary says how
  many were skipped.
- **What-if with an unknown threshold name or an invalid value.** The AI reports the problem. Nothing
  is re-rated.
- **Operator asks the AI to change the official status.** The AI explains that statuses come from the
  rules. It can show a what-if, but it never changes the stored status.
- **Conversation about a defect that no longer exists** (re-analysed run). A clear "defect not found
  in this analysis" message is shown.
- **AI-suggested centre contradicts the detector on a frame where both exist** (evaluation only). It
  is reported in the evaluation and never used to overwrite the detector's centre.

## Requirements *(mandatory)*

### Functional Requirements

#### Principles carried over from 001

- **FR-001**: The rule status and reason of every defect MUST be identical with and without the AI
  layer. The only exception is AI-centre re-rating (FR-020–FR-023), which is always marked
  provisional and keeps the original escalation in the record.
- **FR-002**: Every AI output MUST be labelled "AI second opinion — not a decision" and name the AI
  model used. It MUST NOT contain or be shown as a probability or percentage confidence.
- **FR-003**: When AI access is unavailable, the system MUST produce all 001 outputs unchanged and
  mark AI fields as "not requested" or `AI unavailable: <reason>`.
- **FR-004**: The system MUST state, in the output limitations, that frames and measurements are sent
  to an external AI service, and which data sets this was done for.

#### Second opinion (US1)

- **FR-005**: The system MUST select for second opinion every escalated defect and every borderline
  defect. A defect is borderline when any measured value used by a rule is within a configurable
  band of its threshold (default ±15%). Any other defect MUST be selectable on request.
- **FR-006**: For each selected defect the system MUST assemble a case file containing:
  - the annotated best frame and an unannotated crop around the defect;
  - in run mode, up to 2 neighbouring frames where the defect was also seen;
  - its measurements (clock, span, orientation, length, width, branching, cluster);
  - the fired rules with their thresholds, each marked as the team's assumption;
  - frame quality, the pipe-centre note, and change history.
- **FR-007**: The opinion MUST contain:
  - a verdict (agree / disagree / cannot tell);
  - a suggested status (one of the five statuses, or none);
  - a seen class (crack / joint / root / debris / deposit / other);
  - a list of visual findings;
  - a disagreement reason (when the verdict is disagree);
  - at least one check for a human.
- **FR-008**: The system MUST validate every AI answer against the opinion format and reject invalid
  answers (see Edge Cases). Only valid opinions are stored.
- **FR-009**: Opinions MUST be stored as an optional addition to the 001 output, with the output
  contract version raised in a backward-compatible way (1.0 → 1.1). Existing consumers MUST keep
  working.
- **FR-010**: The pipe summary MUST report the counts of agree / disagree / cannot tell / not
  requested / unavailable, and list the defect IDs where the AI disagrees.
- **FR-011**: The annotated frames MUST show the AI verdict and suggested status next to the rule
  status for defects that have an opinion.
- **FR-012**: The system MUST apply a configurable upper limit on opinions per run and report how
  many defects were skipped because of it.

#### Conversation (US2)

- **FR-013**: The operator MUST be able to start a conversation scoped to one defect or to a whole
  analysed run (optionally with its previous-run comparison).
- **FR-014**: The AI MUST obtain facts only by looking them up in the analysis through a fixed set of
  operations:
  - list defects (filter by status / change label);
  - get one defect;
  - view a frame;
  - get coverage and unverified stretches;
  - get the comparison with the previous run;
  - explain a rule and its assumption note;
  - what-if re-rating;
  - get a defect's AI opinion.
- **FR-015**: Every numeric value in an answer MUST come from a lookup in the same conversation, and
  every claim about a defect MUST cite its defect ID.
- **FR-016**: What-if re-rating MUST:
  - apply the given threshold changes to a copy of the configuration;
  - re-rate all defects with the 001 rules;
  - return the list of defects whose status changes (old → new, with the new reason);
  - leave the stored analysis and the configuration file untouched.
- **FR-017**: When an answer refers to a frame, the conversation output MUST include a frame
  reference the shared UI can display.
- **FR-018**: The conversation output MUST be delivered progressively, and it MUST expose the lookup
  steps taken so the UI can show them.
- **FR-019**: The AI MUST decline to change official statuses and MUST say "not available in this
  analysis" for facts it cannot look up.

#### AI pipe centre (US3)

- **FR-020**: For every frame whose pipe centre was not found and that holds at least one defect,
  the system MUST ask the AI for the view type (tunnel / wall close-up / manhole entrance / other /
  cannot tell) and, for tunnel views, the pipe-axis point.
- **FR-021**: The system MUST check the suggested point (inside the image). For tunnel views it MUST
  then re-measure and re-rate the frame's defects with that centre using the unchanged 001
  geometry and rules.
- **FR-022**: Re-rated defects MUST be marked provisional, with position source "AI-suggested" and the
  reason suffix "position from AI-suggested pipe centre — confirm". The original escalation reason
  MUST remain in the defect's record.
- **FR-023**: The pipe summary MUST count provisional defects separately. Provisional statuses count
  toward the pipe status and the summary reason says that they are provisional.
- **FR-024**: The system MUST provide an evaluation run that reports, on real frames:
  - the AI centre error against the built-in detector (median and 90th percentile, in pixels and
    relative to image size, with the frame count);
  - the agreement of the AI seen class with human labels, per class, with counts.

#### Interface for the shared UI

- **FR-025**: The system MUST expose a machine-readable interface for the team's shared UI that
  provides:
  - the analysis results (defects, summary, frames);
  - frame and annotated images;
  - requesting a second opinion for a defect;
  - starting and continuing a conversation, with progressive output.
- **FR-026**: The interface MUST be documented as a published contract with examples, versioned, so
  the UI teammate can integrate without reading the code.
- **FR-027**: The system MUST NOT include its own end-user UI. A minimal debug client for testing the
  interface is allowed.

#### Repeatability and configuration

- **FR-028**: AI answers MUST be stored and reused when the same case file (images, measurements,
  thresholds, request type, AI model) is requested again, so repeated runs give identical output.
- **FR-029**: All AI-layer settings MUST live in the existing single configuration file, each marked as
  an assumption:
  - the borderline band;
  - the per-run limit;
  - the model;
  - the neighbour-frame count;
  - timeouts.

### Key Entities *(include if feature involves data)*

- **Case file**: everything the AI sees about one defect (images, measurements, fired rules and
  thresholds, quality and centre notes, change history). It is identified by its content, so equal
  case files reuse the same answer.
- **AI opinion**: the structured second opinion attached to one defect. Fields: verdict, suggested
  status, seen class, findings, disagreement reason, human checks, model, label, origin (fresh /
  reused).
- **AI centre suggestion**: the view type and axis point proposed for one frame. It records whether
  it was applied and links to the defects re-rated with it.
- **Provisional rating**: a defect status and reason computed with an AI-suggested centre. It sits
  alongside the original escalation reason.
- **Conversation**: an operator–AI exchange scoped to a defect or a run. It holds the messages, the
  lookup steps with their results, and frame references.
- **What-if result**: the threshold changes requested and the list of defects whose status would
  change (old → new, with reason). It is never stored as the official result.
- **Evaluation report**: the centre-error statistics and class-agreement table, with counts and the
  data set used.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the fake runs and on the 18 selected real frames, 100% of escalated and borderline
  defects (within the per-run limit) receive an AI opinion or an explicit "unavailable" record.
  No rule status or reason changes, with the AI-centre provisional ratings as the only
  exception.
- **SC-002**: 100% of AI outputs carry the "not a decision" label and the model name, and none shows a
  probability or percentage confidence.
- **SC-003**: On fake run B vs A, the conversation answers both reference questions ("worst defect and
  why", "what if the repair span threshold were 130°") with the correct defect IDs. Every number
  in the answers matches the analysis or the deterministic re-rating.
- **SC-004**: On the full real data set, the number of defects escalated for "pipe centre not found"
  drops by at least half. 100% of the re-rated defects are marked provisional with the
  AI-suggested source.
- **SC-005**: The evaluation report is produced and states the AI centre error (median and 90th
  percentile) on at least 100 frames and the class agreement per class with counts. The numbers
  are reported whatever they turn out to be.
- **SC-006**: Re-running the demo with stored AI answers gives byte-identical outputs. Opinions for
  the demo data appear within a few seconds each when fresh, and instantly when reused.
- **SC-007**: With AI access switched off, the 001 demo and tests pass unchanged.
- **SC-008**: The UI teammate can integrate the opinion and conversation features using only the
  published interface contract and its examples. It is ready before the demo.
- **SC-009**: In the 3-minute pitch, a viewer sees one escalated real defect get an AI opinion and
  the conversation answer one what-if question within 60 seconds of demo time.

## Assumptions

- Demo data (decided 2026-11-28): segmentation will work reliably only on 1–2 curated videos
  recorded in controlled conditions, plus the fake runs. The feature is built and tuned for these
  inputs; robustness to arbitrary footage or models is out of scope. The real Roboflow frames are
  used only for the US3 evaluation numbers.
- The shared UI is built by the team's UI teammate. This feature only provides the interface and its
  contract (decided 2026-11-28: everything in one UI).
- The AI is an external vision-capable language model service (Claude, per the team's choice).
  Network access and credentials are available during development and the demo. Stored answers
  cover the demo if the network fails.
- Sending frames to an external service is acceptable for synthetic data and the CC BY 4.0 Roboflow
  frames. Customer footage would need explicit consent, which is out of scope for the hackathon.
- AI-centre re-ratings are applied automatically and marked provisional (decided 2026-11-28), not
  held for operator confirmation.
- The default selection is escalated plus borderline defects, with a ±15% band (decided 2026-11-28).
- What-if re-rating uses the 001 rules unchanged; this feature adds no new rules.
- AI answers are not deterministic by nature. Repeatability comes from storing and reusing answers
  per case file. This, and the fact that the AI never sets official statuses, keeps Constitution III
  satisfied. Provisional AI-centre ratings are the one controlled exception and are always
  labelled.
- One conversation is one operator. Multi-user collaboration and long-term conversation history
  are out of scope.
- Out of scope: replacing rule statuses with AI, model training or fine-tuning, building the UI,
  OCR of the distance counter, CLIP-style similarity search (possible later feature).

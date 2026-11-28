<!--
Sync Impact Report
- Version change: (unversioned template) → 1.0.0
- Modified principles: all template placeholders replaced (initial adoption)
  - [PRINCIPLE_1_NAME] → I. End-to-End Pipeline First
  - [PRINCIPLE_2_NAME] → II. Every Status Has a Reason
  - [PRINCIPLE_3_NAME] → III. Deterministic Rules, One Config
  - [PRINCIPLE_4_NAME] → IV. Explicit JSON Contracts
  - [PRINCIPLE_5_NAME] → V. Simple Stack, No Training
  - Added: VI. Honest About Limits
  - Added: VII. Small, Testable Units and a One-Command Demo
- Added sections: Scope & Constraints, Development Workflow
- Removed sections: none
- Templates: not modified (they read the constitution at runtime)
- Deferred TODOs: none
-->

# Pipe Analysis Constitution

Post-processing module for a sewer-inspection prototype (AAU Hackathon, "The $15-an-Hour Expert"
challenge). It turns per-frame crack segmentation masks into an actionable decision per defect and
per pipe for an operator who is NOT a certified inspector.

## Core Principles

### I. End-to-End Pipeline First

- A thin, working pipeline from input masks to output decisions MUST exist before any stage is
  refined or polished.
- Every stage MUST run on synthetic/fake data (generated masks and frame metadata) before real
  data is available; fake-data fixtures are part of the deliverable.
- Work MUST be prioritised so that a runnable end-to-end result exists at every checkpoint.

Rationale: one developer, ~20 hours, and the model output arrives late; a complete thin slice
beats a polished partial one at the Sunday 10:00 deadline.

### II. Every Status Has a Reason

- Every defect status (OK / monitor / plan repair / urgent / escalate to specialist) and every
  pipe-level status MUST carry a human-readable reason naming the measured values and the rule
  that fired (e.g. "crack length 0.42 m > 0.30 m threshold").
- No unexplained numeric scores MAY appear in user-facing output.
- Model confidence values MUST NOT be presented or labelled as probabilities; they are reported,
  if at all, as raw model scores.
- Change since the previous inspection MUST be explained the same way (what changed, by how much).

Rationale: the user is not a certified inspector and must be able to trust and defend a decision.

### III. Deterministic Rules, One Config

- Geometry extraction and severity classification MUST be deterministic and rule-based: same
  input and config produce identical output.
- All thresholds and tunable constants MUST live in a single config file; no magic numbers in
  code.
- Every threshold in the config MUST be labelled as the team's own assumption (with a short note
  on its origin) unless it cites a real standard.

Rationale: with ~20 labelled images, learned severity is not credible; explicit rules are
auditable and easy to adjust live during the demo.

### IV. Explicit JSON Contracts

- The input contract (frames + masks + frame metadata such as distance) and the output contract
  (defects + pipe summary + comparison with previous inspection) MUST be documented as JSON
  schemas with example files.
- Output MUST include a schema/contract version field; breaking changes MUST bump it.
- The module MUST validate input against the contract and fail with a clear message on mismatch.

Rationale: lets the model and UI teammates integrate independently and in parallel.

### V. Simple Stack, No Training

- Implementation MUST use Python 3.11 with numpy, opencv and matplotlib; any additional
  dependency requires a written justification in the plan.
- This module MUST NOT train or fine-tune models; it only consumes masks.

Rationale: minimal setup risk and debugging surface under time pressure.

### VI. Honest About Limits

- Low-quality frames (blur, darkness, occlusion, missing distance) MUST be detected and flagged,
  not silently dropped.
- Pipe sections that were not observed or could not be assessed MUST be reported as
  "unverified", never as OK.
- Output MUST state known limitations (small dataset, assumed thresholds, distance-overlay
  uncertainty) where they affect a decision; when in doubt the status MUST be "escalate to
  specialist".

Rationale: a false "OK" is the most dangerous output for an operator without inspection training.

### VII. Small, Testable Units and a One-Command Demo

- Logic MUST be split into small, pure functions with explicit inputs and outputs; I/O is kept at
  the edges.
- Core rules (geometry, severity, change detection, quality flags) MUST have unit tests runnable
  on fake data.
- A single demo command MUST produce all outputs (JSON + visualisations) from sample input in one
  run.

Rationale: fast iteration, confidence before the demo, and a reproducible judge-facing result.

## Scope & Constraints

- Inputs: per-frame crack masks from a teammate's segmentation model; footage from a small
  robot-mounted camera and public CCTV sewer videos with on-screen distance overlay.
- Data available: 2 videos and ~20 labelled images; designs MUST NOT assume more.
- Outputs: per-defect decision with reason, per-pipe summary, change vs. previous inspection,
  quality/unverified flags, and simple matplotlib/opencv visualisations.
- Out of scope: model training, certified-inspection grading claims, production deployment.
- Time box: one developer, ~20 working hours, deadline Sunday 10:00.

## Development Workflow

- Order of work: contracts + fake data → thin end-to-end pipeline → rules and tests →
  real-data integration → visual polish.
- Each feature plan MUST pass a Constitution Check against Principles I–VII before
  implementation.
- The demo command MUST stay green after every merged change; a broken demo blocks new work.
- Threshold changes are made only in the config file and noted in its comments.

## Governance

- This constitution supersedes other practices for this module. Plans, specs and tasks MUST be
  checked against it; deviations MUST be justified in the plan's Complexity Tracking section.
- Amendments: edit this file via `/speckit-constitution`, record the change in the Sync Impact
  Report, and bump the version.
- Versioning: MAJOR for removed or redefined principles; MINOR for new principles/sections or
  materially expanded guidance; PATCH for wording and clarifications.
- Compliance review: before the final demo, review outputs for unexplained scores, hidden
  low-quality frames and hard-coded thresholds.

**Version**: 1.0.0 | **Ratified**: 2026-11-28 | **Last Amended**: 2026-11-28

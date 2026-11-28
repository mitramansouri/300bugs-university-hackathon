# Implementation Plan: Defect Analysis (Masks → Inspection Decision)

**Branch**: `001-defect-analysis` | **Date**: 2026-11-28 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-defect-analysis/spec.md`

## Summary

A Python command-line module turns crack masks from the segmentation model (COCO export) plus
optional per-frame metadata (distance in metres from the camera-tracking teammate) into an
explained inspection decision:

- a register of defects with location, size, type, status and a one-line reason;
- a pipe summary with verified and unverified stretches;
- a comparison with the previous run;
- an unrolled pipe-map image, annotated frames, and `defects.json` for the UI.

The approach is deterministic image geometry relative to a detected pipe center (dark vanishing
point), followed by max-of-rules severity with all thresholds in one TOML config. Delivery order:
still-image assessment first (works on the model team's labelled images today), then run mode
(merging, coverage, map, comparison) on synthetic runs, then real data.

## Technical Context

**Language/Version**: Python 3.11, in a `uv` virtualenv; the system Python is 3.15
([research R1](research.md#r1-python-version-and-environment)).

**Primary Dependencies**: numpy, opencv-python, matplotlib. Dev only: pytest. Stdlib: tomllib,
argparse, json.

**Storage**: Files only. Input `coco.json`, optional `run.json` and image files. Output
`out/<pipe>_<label>/` containing `defects.json`, PNGs and `summary.txt`.

**Testing**: pytest: unit tests per function, integration tests on synthetic runs against
`expected.json`, and a contract test on `defects.json`.

**Target Platform**: Developer laptop (macOS/Linux), run from the CLI.

**Project Type**: CLI tool plus a library package (`pipe_analysis`).

**Performance Goals**: Full demo (≈250 synthetic frames across 3 runs plus still images) in
under 60 s (SC-001). A real run of a few hundred frames at 640–1280 px in under 2 min.

**Constraints**: Deterministic output (same input and config give byte-identical JSON). No model
training. No network. All thresholds in `config/thresholds.toml`.

**Scale/Scope**: About 20 labelled still images, 2 videos (sampled to a few hundred frames),
1–3 pipes. One developer, ~20 h.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Principle | How the plan complies | Status |
| --- | --- | --- | --- |
| I | End-to-end pipeline first; runs on fake data | `fake` generator plus `demo` command; a thin pipeline across all stages is built before any stage is refined (task order in `tasks.md`) | ✅ |
| II | Every status has a reason; scores are not probabilities | Every defect and pipe status carries a `reason` built from rule id, value and threshold; the field is named `model_score` with `model_score_note: "raw model score, not a probability"` | ✅ |
| III | Deterministic rules; one config; thresholds labelled as assumptions | Max-of-rules (R12); `config/thresholds.toml` with `# ASSUMPTION` on every value; `config_used` echoed in the output | ✅ |
| IV | Clear JSON contracts | [contracts/](contracts/) holds input (COCO profile plus `run.json`) and output (`defects.json`) schemas with examples, plus `schema_version`; inputs validated with field-level errors | ✅ |
| V | Python 3.11, numpy/opencv/matplotlib, no training | Same stack; pytest is dev-only (see Complexity Tracking) | ✅ (justified) |
| VI | Honest about limits | Frame quality flags, `quality: unknown`, unverified stretches, "not available (close-up view)", `approximate` labels, `limitations[]` in the output, escalate rules | ✅ |
| VII | Small testable functions; one demo command | Flat modules of pure functions, I/O only in `io_*` and `cli`; `python -m pipe_analysis demo` | ✅ |

**Post-design re-check (after Phase 1)**: ✅ all principles still satisfied.

- The data model keeps `reason` mandatory on every status-bearing entity.
- The output schema includes `limitations`, `config_used` and `schema_version`.
- No new dependencies were introduced during design.

## Project Structure

### Documentation (this feature)

```text
specs/001-defect-analysis/
├── spec.md              # What and why (done, clarified)
├── plan.md              # This file
├── research.md          # Phase 0: technical decisions R1–R18
├── data-model.md        # Phase 1: entities and fields
├── quickstart.md        # Phase 1: how to run and validate
├── contracts/
│   ├── README.md                     # Overview for teammates (Mitra / Egor / UI)
│   ├── input-coco-profile.md         # Which COCO fields we read
│   ├── run.schema.json               # run.json (metadata from distance provider)
│   ├── defects.schema.json           # defects.json (output for UI)
│   ├── examples/run.example.json
│   ├── examples/defects.example.json
│   └── cli.md                        # Command-line interface
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks, not created here)
```

### Source Code (pipe-analysis/)

```text
pipe-analysis/
├── requirements.txt               # numpy, opencv-python, matplotlib
├── requirements-dev.txt           # + pytest (dev only)
├── .venv/                         # Python 3.11 (uv), gitignored
├── config/
│   └── thresholds.toml            # ALL thresholds, each marked ASSUMPTION / SOURCE
├── pipe_analysis/                 # package (flat layout: `python -m pipe_analysis` works from here)
│   ├── models.py                  # dataclasses + enums from data-model.md
│   ├── __init__.py
│   ├── __main__.py                # python -m pipe_analysis → cli.main()
│   ├── cli.py                     # argparse: analyze / demo / fake
│   ├── config.py                  # load + validate thresholds.toml → Config dataclass
│   ├── io_input.py                # load coco.json + run.json, validate, join → Frame list
│   ├── masks.py                   # polygon / uncompressed RLE → binary mask; split components
│   ├── quality.py                 # frame quality (dark / blurred / unknown)
│   ├── pipe_center.py             # view type + pipe center detection
│   ├── skeleton.py                # Zhang–Suen thinning, endpoints, branch points, pruning
│   ├── geometry.py                # clock, span, orientation, length, width, branching, cluster
│   ├── merge.py                   # observations → defects (run mode), best frame, IDs
│   ├── rules.py                   # status rules → (status, reason, fired_rules)
│   ├── coverage.py                # verified / unverified stretches
│   ├── compare.py                 # match with previous defects.json → change labels
│   ├── summary.py                 # pipe summary
│   ├── render.py                  # unrolled.png, annotated frames, summary.txt
│   ├── io_output.py               # build + write defects.json (schema_version, limitations)
│   ├── pipeline.py                # orchestration: analyze(inputs, config, previous) → Result
│   └── fake.py                    # synthetic tunnel images, COCO, run.json, expected.json
├── tests/
│   ├── unit/                      # one file per module above
│   ├── integration/               # full pipeline on fake runs vs expected.json
│   └── contract/                  # defects.json validates against schema
├── data/
│   ├── fake/                      # generated (gitignored, recreated by `fake`)
│   └── real/                      # real COCO / images from model team (small, committed)
└── out/                           # generated outputs (gitignored)
```

**Structure Decision**: Single project, flat package layout (no `src/`, no install step), flat modules: one module per pipeline
stage, each a set of pure functions over plain dataclasses defined in `data-model.md`. File I/O
lives only in `io_input.py`, `io_output.py`, `render.py` and `cli.py`. This matches
Constitution VII and keeps each stage testable on synthetic arrays.

## Pipeline Flow

```text
coco.json (+ run.json) + images
   │  io_input: validate, join by file_name      → Frame[] with Observation[]
   │  quality:  usable / too_dark / blurred / unknown
   │  pipe_center: view = tunnel | close_up | unknown; center (cx, cy, r_far)
   │  masks + geometry: per observation → clock, span, orientation, length, width, arms, cluster
   │
   ├─ still-image mode (no run.json): each observation → its own Defect
   └─ run mode: merge → Defect[] (best frame, distance), coverage → UnverifiedStretch[]
   │
   │  compare (optional previous defects.json) → change labels, growth
   │  rules:  each Defect → status + reason (+ growth bump)
   │  summary: pipe status + reason, counts, coverage share
   ▼
out/<pipe>_<label>/defects.json, unrolled.png, annotated/*.png, summary.txt
```

Comparison runs **before** the rules because growth can raise a status (FR-017).

## Phase Output

- **Phase 0**: [research.md](research.md). All technical unknowns are resolved; there are no
  open NEEDS CLARIFICATION items.
- **Phase 1**:
  - [data-model.md](data-model.md);
  - [contracts/](contracts/);
  - [quickstart.md](quickstart.md).

## Complexity Tracking

| Deviation | Why Needed | Simpler Alternative Rejected Because |
| --- | --- | --- |
| `pytest` added (dev-only) beyond numpy/opencv/matplotlib | Constitution VII requires unit tests; pytest fixtures and parametrisation cut test code in half | stdlib `unittest` works but is slower to write under a 20 h limit; it remains a fallback |
| Own Zhang–Suen thinning (~40 lines) instead of a library | Needed for crack length and branching (FR-011b) | `opencv-contrib-python` / scikit-image add dependencies, against Constitution V |
| Compressed COCO RLE not supported | Avoids the `pycocotools` dependency | The model team confirmed they can export polygons |

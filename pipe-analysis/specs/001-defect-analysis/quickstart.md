# Quickstart & Validation

How to set up, run and check that the feature works. Formats are in [contracts/](contracts/);
fields are in [data-model.md](data-model.md).

## Setup (once)

```bash
cd pipe-analysis
uv venv --python 3.11 .venv               # already done on the dev machine
source .venv/bin/activate
uv pip install -r requirements-dev.txt   # numpy, opencv-python, matplotlib + pytest
```

## 1. One-command demo (Constitution VII, SC-001)

```bash
python -m pipe_analysis demo
```

Expected:

- finishes in < 60 s;
- creates `out/demo/PIPE-DEMO-01_A/`, `..._B/`, `..._C/` and `out/demo/stills/`, each with
  `defects.json`, `summary.txt` and `annotated/`; the run folders also contain `unrolled.png`;
- printed overview:
  - **Run A**: pipe `plan_repair` (crack at 7 m, span ≈ 100°).
  - **Run B vs A**:
    - pipe `urgent`;
    - 7 m crack `grown` ≈ 25% and bumped to `urgent`;
    - 10 m crack `new` (`plan_repair`, branching);
    - 12 m `unchanged`;
    - 16 m `not_found`;
    - 17–19 m unverified (`too_dark`).
  - **Run C**: pipe `escalate`, reason "25% of pipe unverified > 20%".
  - **Stills**: every crack has a status and reason; close-ups say "position on pipe unknown
    (close-up view)".

## 2. Automated checks

```bash
pytest                           # all
pytest tests/unit                # per-function geometry / rules / merge / compare
pytest tests/integration         # full pipeline vs data/fake/*/expected.json  (SC-002, SC-003)
pytest tests/contract            # defects.json matches contracts/defects.schema.json
```

All tests must pass before real data is integrated.

## 3. Validation scenarios (map to spec)

| # | Scenario | How to check | Spec |
| --- | --- | --- | --- |
| V1 | Crack drawn 2→4 o'clock is reported at 3 o'clock, span 60° ± 15° | unit test `test_geometry_clock_span` | US1-1 |
| V2 | Radial crack is longitudinal, ring crack is circumferential | unit test `test_orientation` | US1-2 |
| V3 | Crack spanning 11→1 o'clock is handled across 12 | unit test `test_span_wraparound` | Edge case |
| V4 | Same crack in 5 frames gives 1 defect | integration, run A | US2-1, SC-002 |
| V5 | Every status has a reason with value + threshold; no "%" next to `model_score` | contract test | FR-014, SC-004 |
| V6 | Small, narrow crack on a good frame is `ok` with the "acceptable" reason | run A, defect at 3 m | FR-013a |
| V7 | Dark stretch is listed as unverified and never `ok` | run B, 17–19 m | US3-2, SC-005 |
| V8 | >20% unverified gives pipe `escalate` | run C | FR-020 |
| V9 | grown / new / unchanged / not_found labels and growth ± 5 pp | run B vs A | US4, SC-003 |
| V10 | Close-up image gives clock "not available (close-up view)" plus status | stills | US1-6 |
| V11 | Broken input stops with field-level message, exit 2 | `analyze --run` on a file with `distance_m: -1` | FR-003 |
| V12 | Same input twice gives identical `defects.json` | `diff` of two runs | Constitution III |

## 4. Real data (User Story 5)

```bash
# still images from the model team (no distances yet)
python -m pipe_analysis analyze --coco data/real/coco.json --images data/real/images

# once distances exist (Egor's run.json)
python -m pipe_analysis analyze --coco data/real/coco.json --images data/real/images \
    --run data/real/run.json
```

Expected:

- completes without editing the input;
- low-quality frames and close-ups are flagged, not hidden;
- `summary.txt` reads sensibly to a non-expert (SC-006: pipe status and worst defect location
  within 2 minutes).

## 5. Tuning

Edit numbers in `config/thresholds.toml` only (every value is marked `# ASSUMPTION`), then
re-run `demo`. Changes are visible in `config_used` inside `defects.json`.

# pipe-analysis

Turns crack masks from the segmentation model (COCO export) into an **explained inspection
decision**: where each crack is (metres, clock position), how bad it is (ok / monitor /
plan_repair / urgent / escalate) and why, which stretches of pipe were not verified, and what
changed since the previous inspection.

No model training, no network: deterministic geometry + rules. Every threshold lives in
[`config/thresholds.toml`](config/thresholds.toml) and is marked as the team's assumption.

## Setup

```bash
cd pipe-analysis
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
```

## Demo (synthetic pipe, 2025 vs 2026)

```bash
.venv/bin/python -m pipe_analysis demo
```

Generates `data/fake/`, analyses run A (2025), then run B (2026) against A and prints a short
story. Look at:

- `out/demo/run_B/unrolled.png`: pipe map (x = metres, y = clock), cracks coloured by status,
  ★ new / ↑ grown / ✕ no longer found, hatched = unverified;
- `out/demo/run_B/annotated/*.png`: best frame of each crack with outline, centre and reason;
- `out/demo/run_B/summary.txt` and `defects.json` (the contract for the UI).

## AI expert (second opinion + chat) and the shared UI

```bash
echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env       # never committed
.venv/bin/python -m pipe_analysis ui-demo         # demo data + AI opinions + API on :8765
```

An AI (Claude Sonnet 5.5) gives an advisory second opinion on escalated or borderline defects and
answers questions about the analysis through a local HTTP API. Statuses still come from the rules.
For the UI teammate, see [UI_TESTING.md](UI_TESTING.md) (setup, API calls, two test scenarios). The
contract is [specs/002-ai-expert/contracts/api.md](specs/002-ai-expert/contracts/api.md).
`analyze --ai` / `demo --ai` add opinions to `defects.json`. `serve --out <run>` serves any run.

## Real data

```bash
# still images (no run.json): every image is assessed on its own
.venv/bin/python -m pipe_analysis analyze --coco path/to/_annotations.coco.json \
    --images path/to/images --out out/real

# hand-drawn polygons (e.g. Roboflow labels): width and branching are not measurable
.venv/bin/python -m pipe_analysis analyze ... --coarse-masks

# inspection run with distances (run.json) and comparison with last year's output
.venv/bin/python -m pipe_analysis analyze --coco coco.json --images frames/ \
    --run run.json --previous out/<pipe>_<last run>/defects.json
```

Input formats: [`specs/001-defect-analysis/contracts/`](specs/001-defect-analysis/contracts/)
(COCO profile, `run.json`, `defects.json`). Exit codes: 0 ok, 2 invalid input, 3 `--previous`
is for another pipe.

## Thresholds

All in `config/thresholds.toml` (span, width, branching, growth, frame quality, pipe-centre
detection, merging, coverage, which class names count as a crack). Change values there, never
in code; the values used are echoed into every `defects.json` under `config_used`.

## Tests

```bash
.venv/bin/python -m pytest
```

Notes on real images (what works, what does not): [`data/real/NOTES.md`](data/real/NOTES.md).

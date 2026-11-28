# Quickstart: AI Expert

Validation guide for [spec.md](spec.md). The interface is described in
[contracts/api.md](contracts/api.md), the fields in [data-model.md](data-model.md).

## Prerequisites

```bash
cd pipe-analysis
.venv/bin/pip install -r requirements.txt          # now includes anthropic
ant auth status    # or: export ANTHROPIC_API_KEY=...   (only for fresh AI calls)
```

The commands that read only from the cache (`--ai-cache-dir data/ai_cache`) need no credentials.

## 1. Second opinion on fake runs (US1)

```bash
.venv/bin/python -m pipe_analysis demo --ai
```

Expected:

- `out/demo/run_B/defects.json` has `schema_version` "1.1".
- Every escalated or borderline defect has `ai_opinion.status` set to `done` (or `unavailable`
  with a reason).
- Rule `status`/`reason` are identical to `demo` without `--ai` (diff the two files with `ai_*`
  fields removed).
- `summary.txt` has an "AI second opinion" line with the counts and disagreements.
- Running the command again returns `origin: cached` everywhere, and `defects.json` is
  byte-identical.

Offline check: run `[ai] enabled = false` or unset the credentials, then run again. Every opinion
reads `not_requested` or `unavailable`, and the 001 tests still pass:
`.venv/bin/python -m pytest -q`.

## 2. API + chat (US2)

```bash
.venv/bin/python -m pipe_analysis serve --out out/demo/run_B
curl -s localhost:8765/api/run | head -c 300
curl -s -X POST localhost:8765/api/defects/D-002/opinion -d '{}'
curl -s -X POST localhost:8765/api/whatif -d '{"overrides":{"rules.span_repair_deg":130}}'
curl -N -X POST localhost:8765/api/chat \
  -d '{"scope":"run","message":"What is the worst defect and why?"}'
```

Expected:

- The chat stream shows `tool_call`/`tool_result` events, then `text`, then `done`.
- The answer names D-002 (7 m, urgent, grown 25%) with its rule and threshold.
- The what-if question lists exactly the changes that `POST /api/whatif` returns.
- `defects.json` and `config/thresholds.toml` are unchanged afterwards.

## 3. AI pipe centre + evaluation (US3)

```bash
.venv/bin/python -m pipe_analysis analyze --coco Annotation.v1i.coco/train/_annotations.coco.json \
    --images Annotation.v1i.coco/train --out out/real_all --coarse-masks --ai
.venv/bin/python -m pipe_analysis ai-eval --out out/real_all
```

Expected:

- `pipe.ai_summary.escalations_recovered` is at least half of the 001 "pipe centre not found"
  escalations (SC-004).
- All recovered defects have `provisional: true` and `position_source: "ai_suggested"`, and their
  reason ends with "— confirm".
- `out/real_all/ai/eval.md` gives the centre error (median/P90, on ≥ 100 frames) and the per-class
  agreement with counts. Copy the numbers into `data/real/NOTES.md`.

## 4. Curated videos (demo)

The segmentation teammate provides `coco.json`, `run.json` and the frames for each video. Then:

```bash
.venv/bin/python -m pipe_analysis analyze --coco <video>/coco.json --images <video>/frames \
    --run <video>/run.json --out out/video1 --ai --ai-cache-dir data/ai_cache
.venv/bin/python -m pipe_analysis serve --out out/video1
```

The UI teammate points the shared UI at the server. Commit `data/ai_cache/` so the pitch works
offline.

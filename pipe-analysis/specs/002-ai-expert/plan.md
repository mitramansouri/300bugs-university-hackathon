# Implementation Plan: AI Expert (Second Opinion, Chat, AI Pipe Centre)

**Branch**: `002-ai-expert` (work continues on git branch `pipe-analysis`) | **Date**: 2026-11-28 |
**Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-ai-expert/spec.md`

## Summary

An AI layer is added on top of the 001 pipeline. The rule engine stays the decision-maker.

- **Second opinion.** A vision model (Claude Sonnet 5.5) receives a case file (frames, measurements,
  fired rules) for each escalated or borderline defect. It returns a schema-validated opinion,
  which is stored as `ai_opinion` in `defects.json` (schema 1.1).
- **Chat.** A tool-using conversation answers from the analysis only. Its tools are thin wrappers
  around the 001 data and rules, including a what-if re-rating on a config copy.
- **AI pipe centre.** For frames without a detected centre, the model suggests the view and the axis
  point. Defects are re-measured with the unchanged 001 geometry and rules and marked provisional.
- **Interface.** A stdlib HTTP server exposes JSON endpoints and a Server-Sent-Events chat stream
  for the team's shared UI.
- **Caching.** Every AI answer is cached on disk by content hash, so demo reruns are byte-identical
  and work offline.

Delivery is demo-first: second opinion and chat end-to-end on the fake runs and the curated videos
come first, then the AI centre and the evaluation numbers. No robustness work for arbitrary
footage.

## Technical Context

**Language/Version**: Python 3.11 (existing `.venv`).

**Primary Dependencies**:

- From 001: numpy, opencv-python, matplotlib.
- New: `anthropic` (official Claude SDK, 1.x). It brings `pydantic` with it, which we use to
  validate AI output.
- HTTP server: stdlib `http.server` (`ThreadingHTTPServer`) with Server-Sent Events. No web
  framework ([R4](research.md#r4-http-interface-stdlib-server--sse)).

**Storage**: Files only.

- `out/<run>/defects.json` (1.1) and `out/<run>/ai/` (case files, cache, conversations, eval report).
- `config/thresholds.toml` gains an `[ai]` group.

**Testing**: pytest with a `FakeAI` client that returns canned answers, so no test touches the
network. Unit tests cover selection, case-file building, opinion validation, what-if diff and
centre re-rating. One integration test runs `analyze --ai` with `FakeAI` on fake run B, and one
API smoke test.

**Target Platform**: Developer laptop (macOS) running the analysis and the API server. The shared
UI runs in a browser on the same machine or LAN.

**Project Type**: Library + CLI (existing `pipe_analysis`), plus a local HTTP API.

**Performance Goals**:

- A fresh opinion takes ~5–20 s. Opinions run in parallel, 4 at a time by default.
- Cached opinions return in under 50 ms.
- First chat text appears in under ~3 s. A typical answer takes 2–4 tool calls.

**Constraints**:

- The rule status and reason must be unchanged (FR-001).
- The UI must get an answer even without network: AI-off and cache-hit paths must work offline.
- All AI settings live in `config/thresholds.toml` `[ai]` (Constitution III).
- Frames go to the Anthropic API, which is stated in `limitations` (FR-004).

**Scale/Scope**:

- 1–2 curated videos (a few hundred frames, 5–20 defects each) plus fake runs A/B.
- 593 Roboflow frames are used only for the US3 evaluation, once, offline afterwards via the cache.
- One developer, about 8–10 hours.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Principle | How the plan complies | Status |
| --- | --- | --- | --- |
| I | End-to-end first, fake data | Round 1 delivers opinion + chat + API end-to-end on fake run B with `FakeAI` and with the real model; the cache makes the demo replayable offline | ✅ |
| II | Every status has a reason; no probabilities | Rule `status`/`reason` untouched. `ai_opinion` carries `label: "AI second opinion — not a decision"` and the model name, and its schema has **no** numeric confidence field. Provisional ratings get the reason suffix "position from AI-suggested pipe centre — confirm" | ✅ |
| III | Deterministic rules, one config | Rules unchanged. AI is advisory, except for provisional centre ratings (labelled). Repeatability via content-hash cache → byte-identical reruns. All AI knobs in `[ai]` with `# ASSUMPTION` | ⚠️ justified (Complexity Tracking) |
| IV | Explicit JSON contracts | `defects.schema.json` 1.1 (additive), `ai-opinion.schema.json`, `api.md` with SSE event types and examples. AI output validated against the schema; invalid answers rejected | ✅ |
| V | Simple stack, no training | One new dependency, `anthropic`, justified below. No training or fine-tuning | ⚠️ justified |
| VI | Honest about limits | `cannot_tell` verdict, `AI unavailable: <reason>`, external-service note in `limitations`, provisional marking, evaluation report with real numbers whatever they are | ✅ |
| VII | Small testable units; one demo command | AI logic split into pure functions (select, case file, parse, what-if diff, re-rate). The API client is injected and replaced by `FakeAI` in tests. `demo --ai` runs everything | ✅ |

**Post-design re-check (after Phase 1)**: ✅ no new violations.

- The data model adds only optional fields.
- The contracts keep 1.0 consumers working.
- The model ID, effort and limits are config values.

## Project Structure

### Documentation (this feature)

```text
specs/002-ai-expert/
├── spec.md
├── plan.md              # this file
├── research.md          # R1–R10
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.md                         # HTTP endpoints + SSE chat events (for the UI teammate)
│   ├── ai-opinion.schema.json         # one AI opinion
│   └── examples/
│       ├── opinion.example.json
│       └── chat-stream.example.txt
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (pipe-analysis/)

```text
pipe_analysis/
├── ai/
│   ├── __init__.py
│   ├── client.py        # AIClient protocol; AnthropicClient (SDK, fallbacks, timeouts); FakeAI; content-hash cache
│   ├── select.py        # which defects get an opinion: escalate + borderline band, per-run limit
│   ├── casefile.py      # build case file: images (annotated best, crop, neighbours) + facts JSON
│   ├── opinion.py       # prompt, schema (pydantic), validate/normalise, attach to Defect
│   ├── centre.py        # ask view + axis point; re-measure + re-rate (provisional)
│   ├── whatif.py        # defects.json → Defect objects; re-rate on config copy; diff
│   ├── tools.py         # chat tools: list/get defect, view frame, coverage, compare, explain rule, what-if, opinion
│   ├── chat.py          # streaming tool loop → event generator (text / tool_call / tool_result / frame / done / error)
│   └── evaluate.py      # centre error vs detector, class agreement vs labels → report
├── server.py            # ThreadingHTTPServer: JSON endpoints + SSE chat; CORS for the UI dev server
├── cli.py               # + `analyze --ai`, `serve`, `ai-eval`, `demo --ai`
├── pipeline.py          # + optional AI step after rating (opinions, centre re-rating)
├── io_output.py         # schema 1.1: ai_opinion, provisional fields, ai summary, limitations
├── render.py            # + AI label on annotated frames
├── summary.py           # + AI counts and provisional count
└── config.py            # + [ai] group
config/thresholds.toml   # + [ai]
tests/
├── test_ai_select.py, test_ai_opinion.py, test_ai_whatif.py, test_ai_centre.py
├── test_ai_demo.py      # analyze --ai with FakeAI on fake run B
└── test_server.py       # GET /api/runs/... + POST opinion + chat SSE with FakeAI
```

**Structure Decision**: The AI code lives in the subpackage `pipe_analysis/ai/`, so the 001 core
stays readable and runs without it. Only `pipeline.py`, `io_output.py`, `render.py`, `summary.py`,
`config.py` and `cli.py` get small optional additions. Network I/O lives only in
`ai/client.py` and `server.py`. Everything else is pure functions over the 001 dataclasses.

## Flow

```text
analyze --ai  (001 pipeline as before)
   rules.rate  →  Defect.status/reason   (unchanged)
   ai.centre   →  frames with no centre: view + axis → re-measure → provisional rating   [Round 2]
   ai.select   →  escalate + borderline (≤ max_opinions_per_run)
   ai.casefile →  images + facts  →  cache key = sha256(model, prompt_version, facts, image bytes)
   ai.opinion  →  cached? reuse : call model → validate → ai_opinion
   summary     →  + ai counts, disagreements, provisional count
   io_output   →  defects.json 1.1, annotated frames with AI label

serve --out out/demo/run_B
   GET  /api/run                     → defects.json
   GET  /api/frames/{id}.png?kind=…  → original / annotated image
   POST /api/defects/{id}/opinion    → opinion (cached or fresh)
   POST /api/chat                    → SSE stream: text / tool_call / tool_result / frame / done
```

## Delivery Rounds (for /speckit-tasks)

1. **Round 1, "Ask the expert"** (P1 + P2, demo core).
   - `[ai]` config, client + cache + `FakeAI`, selection, case file, opinion into `defects.json`.
   - Chat tools including what-if, the chat loop, the server with SSE, and contract examples for the
     UI teammate.
   - Checkpoint: on fake run B the UI teammate can fetch opinions and stream a chat that answers
     "worst defect" and "what if 130°".
2. **Round 2, "Recover the escalations"** (P3).
   - AI centre + provisional re-rating; `ai-eval` on the Roboflow frames, numbers into
     `data/real/NOTES.md`.
3. **Round 3, "Demo polish"**.
   - Run on the curated videos (COCO + `run.json` from the segmentation teammate).
   - AI label on annotated frames, `demo --ai`, cache warmed and committed for an offline pitch,
     README section.

## Complexity Tracking

| Deviation | Why Needed | Simpler Alternative Rejected Because |
| --- | --- | --- |
| New dependency `anthropic` (Constitution V) | The feature is a vision-LLM second opinion and chat; the official SDK gives typed streaming, retries, and server-side refusal fallbacks | Raw HTTP via `urllib` would re-implement streaming/SSE parsing and retries for no gain; other providers were not chosen by the team |
| AI output is not deterministic (Constitution III) | The value of the feature is a model's judgement | Mitigated, not avoided: rule statuses never change; answers are cached by content hash so reruns are byte-identical; provisional centre ratings are always labelled and keep the original escalation |
| Network access (001 plan said "No network") | The model runs as a remote service | AI-off and cache-hit paths keep the 001 behaviour fully offline; the demo cache is committed |

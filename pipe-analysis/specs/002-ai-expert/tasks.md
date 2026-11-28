---

description: "Lean task list for 002-ai-expert: AI second opinion, chat with what-if, AI pipe centre, API for the shared UI, in 3 demo-first rounds"
---

# Tasks: AI Expert (Second Opinion, Chat, AI Pipe Centre), DEMO-FIRST

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

## Demo focus

The 3-minute pitch shows two moments (SC-009):

1. **"Ask the expert".** An escalated defect gets an AI second opinion ("disagree → monitor, here
   is why, check this"), then the chat answers "what is the worst defect and why" and "what if the
   repair threshold were 130°" (D-002 urgent → plan repair, pipe urgent → plan repair).
2. **"Recovered escalation".** A real frame whose pipe centre was not found gets an AI-suggested
   centre and a provisional status, with honest numbers on how accurate the AI centre is.

**Rule for implementation**: build it end-to-end first, for the fake runs and the 1–2 curated
videos only, with no robustness work. Rule statuses never change because of the AI (FR-001).
Every AI setting goes in `config/thresholds.toml` `[ai]`.

**Tests**: minimal. All of them use `FakeAI` and never touch the network.

## Format: `[ID] [P?] [Story] Description`

- Paths are relative to `pipe-analysis/`. The new code lives in `pipe_analysis/ai/`.
- Run with `.venv/bin/python -m pipe_analysis …`. The model is `claude-sonnet-5-5` (research R1).
  The key is `ANTHROPIC_API_KEY` in `.env`, which is gitignored.

---

## Round 1: "Ask the expert" (US1 + US2, the demo core)

### Phase 1: Setup

- [X] T001 Add `anthropic` (1.x, pinned to the installed version) to `requirements.txt`, install it
  into `.venv`, and create `pipe_analysis/ai/__init__.py` plus empty modules `client.py`,
  `select.py`, `casefile.py`, `opinion.py`, `whatif.py`, `tools.py`, `chat.py`, `centre.py` and
  `evaluate.py`. Also create an empty `pipe_analysis/server.py`.
- [X] T002 [P] Add the `[ai]` group to `config/thresholds.toml`.
  - Use the keys and defaults from data-model.md "Config: `[ai]` group", each with a
    `# ASSUMPTION` comment.
  - `model = "claude-sonnet-5-5"`, `effort_opinion = "high"`, `effort_chat = "medium"`.
  - Extend `REQUIRED` in `pipe_analysis/config.py` so missing or unknown `[ai]` keys are rejected.

### Phase 2: Foundational

- [X] T003 Implement `pipe_analysis/ai/client.py` (research R1, R5, R9).
  - **`AIClient` protocol** with two methods:
    - `complete_json(request_type, system, content_blocks, schema, effort) -> dict`;
    - `stream_chat(system, messages, tools, effort) -> iterator of SDK events + final message`.
  - **`AnthropicClient`**:
    - uses `client.beta.messages.create` / `.stream` with `betas=["server-side-fallback-2026-07-01"]`,
      `fallbacks="default"`, `output_config={"effort": …}`, and the timeout from config;
    - for JSON requests, sets `output_config.format` to a JSON schema;
    - does not send `thinking`.
  - **`.env` loader**: a stdlib loader reads `ANTHROPIC_API_KEY` from `.env` if it is not already
    set. The key is never logged.
  - **`AIUnavailable(reason)`** is raised for missing credentials, network errors, timeouts,
    refusals and errors after the SDK's retries.
  - **`FakeAI`**: returns canned answers keyed by `request_type` and defect/frame id. Chat
    answers are scripted (tool calls, then text).
  - **Content-hash cache**: `cached_json(client, key, …)` reads and writes
    `<cache_dir>/<key>.json`.
- [X] T004 Extend the output to schema 1.1 (research R10).
  - **`pipe_analysis/models.py`**: add the optional fields, all with defaults so the 001 behaviour
    is unchanged:
    - data-model.md `Defect.ai_opinion`, `Defect.provisional`, `Defect.position_source`,
      `Defect.original_reason`;
    - `Frame.center_source`, `Frame.ai_view`, `Frame.ai_centre_note`;
    - `PipeSummary.ai_summary`.
  - **`pipe_analysis/io_output.py`**: set `SCHEMA_VERSION = "1.1"`, serialise the new fields and
    add `artifacts.images_dir`.
  - **`specs/001-defect-analysis/contracts/defects.schema.json`**: mark the new fields as optional
    and reference `specs/002-ai-expert/contracts/ai-opinion.schema.json` for `ai_opinion`.

**Checkpoint**: `pytest` and `demo` from 001 still pass. The only diff in `defects.json` is
`schema_version` plus the null/default AI fields.

### Phase 3: User Story 1, second opinion (P1) 🎯 MVP

**Goal**: every escalated or borderline defect gets a validated, labelled AI opinion in
`defects.json` and `summary.txt`, and the rule statuses do not change.

**Independent test**: `demo --ai` with `FakeAI`, and once with the real key. Opinions are present,
rule status and reason match plain `demo`, and a rerun is byte-identical (quickstart §1).

- [X] T005 [P] [US1] Implement `pipe_analysis/ai/select.py` (research R6).
  - `select_defects(defects, cfg, requested_ids=()) -> list[(defect, selected_because)]`.
  - Select escalated defects, plus defects within `±borderline_band × threshold` of an active
    rule threshold, plus the requested ones.
  - Order and cut at `max_opinions_per_run`. Defects over the limit get data-model.md
    `AIOpinion.status = skipped_limit`.
  - Fill data-model.md `AIOpinion.selected_because`.
- [X] T006 [P] [US1] Implement `pipe_analysis/ai/casefile.py` (research R7, data-model.md
  CaseFile).
  - **Images**: the annotated best frame, an unannotated crop of the mask bbox with
    `crop_margin`, and up to `neighbour_frames` neighbour frames. All are PNG, ≤ `image_max_px`.
  - **Facts JSON**: measurements, `fired_rules` with thresholds labelled
    "team assumption, not a standard", quality, `center_note`, `change` and 001 limitations.
  - **Key**: sha256 over (request_type, prompt_version, model, effort, facts with sorted keys,
    image hashes).
  - Write it to `out/<run>/ai/casefiles/<key>.json`.
  - A missing image gives data-model.md `AIOpinion.status = no_image`.
- [X] T007 [US1] Implement `pipe_analysis/ai/opinion.py` (research R2).
  - **System prompt**: reviewer for a non-expert operator; `cannot_tell` is fine; no
    probabilities; statuses are advisory; class definitions.
  - **`AIOpinionModel`** (pydantic), with its JSON schema used in `output_config.format`.
  - **`normalise()`** enforces data-model.md `AIOpinion.verdict`, `AIOpinion.suggested_status`,
    `AIOpinion.seen_class` (unknown values go to `raw_unparsed`), `AIOpinion.disagreement_reason`
    and `AIOpinion.human_checks`. An invalid answer gives `status = unavailable`,
    `status_note = "invalid response"`.
  - Set data-model.md `AIOpinion.label`, `AIOpinion.model` and `AIOpinion.origin`.
  - **`run_opinions(result, client, cfg)`** runs `concurrency` requests in parallel and attaches
    `Defect.ai_opinion`. It never touches `status`/`reason`.
- [X] T008 [US1] Wire the AI step into `pipe_analysis/pipeline.py` and `pipe_analysis/cli.py`.
  - New flags: `analyze --ai [--ai-cache-dir DIR] [--ai-fake]` and `demo --ai`.
  - The AI step runs after rating.
  - Without `--ai`, every defect's `ai_opinion` is `{"status": "not_requested", …}`.
  - With `--ai`, add the FR-004 line to the `io_output.py` limitations ("frames and measurements
    were sent to an external AI service (<model>) for: <dataset>").
- [X] T009 [US1] Add data-model.md `PipeSummary.ai_summary` to `pipe_analysis/summary.py`: the
  counts, the disagreements and the model. Also add an "AI second opinion: …" line plus an AI
  column in `pipe_analysis/render.py` `write_summary_txt()`.
- [X] T010 [US1] Write `tests/test_ai_opinion.py` with `FakeAI` on fake run B.
  - The selection includes every escalated and borderline defect.
  - A malformed fake answer becomes `unavailable`.
  - Rule `status`/`reason` are identical to the run without AI.
  - A second run hits the cache and `defects.json` is byte-identical.

**Checkpoint US1**: run `demo --ai` with the real key, read the opinions and adjust the prompt if
they are vague (bump `prompt_version`).

### Phase 4: User Story 2, chat with what-if + API (P2)

**Goal**: the shared UI can fetch the run and opinions, ask for an opinion, run a what-if, and
stream a chat that answers only through tools and cites defect IDs.

**Independent test**: quickstart §2 with `curl`. The "worst defect" and "what if 130°" answers
are correct and the files on disk stay unchanged.

- [X] T011 [P] [US2] Implement `pipe_analysis/ai/whatif.py`.
  - `defects_from_json(data) -> list[Defect]` rebuilds the 001 dataclasses (geometry, view,
    usable, class, change) from `defects.json`.
  - `what_if(data, cfg, overrides) -> WhatIfResult`:
    - deep-copy the config;
    - accept only numeric `rules.*` keys, otherwise raise an error;
    - re-rate with `rules.rate`;
    - rebuild the pipe status with `summary.build_summary`.
  - Fill data-model.md `WhatIfResult.changed`, `WhatIfResult.pipe_status` and `WhatIfResult.note`.
- [X] T012 [US2] Implement `pipe_analysis/ai/tools.py`.
  - Eight tools with `strict: true` JSON schemas: `list_defects(status?, change?)`,
    `get_defect(defect_id)`, `view_frame(defect_id, kind)`, `get_coverage()`,
    `get_comparison(defect_id?)`, `explain_rule(rule_id)` (threshold plus the `# ASSUMPTION`
    comment read from the TOML), `what_if(overrides)` and `get_ai_opinion(defect_id)`.
  - Each tool returns `(content_for_model, summary_for_ui, frame_ref | None)`.
  - `view_frame` returns an image block for the model and a `/api/frames/...` reference.
- [X] T013 [US2] Implement `pipe_analysis/ai/chat.py` (research R3).
  - **System prompt**: facts only via tools, cite D-IDs, numbers only from tool results, say "not
    available in this analysis", never change official statuses, remind that thresholds are
    assumptions.
  - **Loop**: a manual streaming tool loop over `client.stream_chat` that yields data-model.md
    ChatEvent items (`text`, `tool_call`, `tool_result`, `frame`, `done`, `error`).
  - Stop at `chat_max_tool_rounds`.
  - `done.cited_defects` = the D-IDs mentioned in the final text.
  - Scope `defect:<id>` preloads that defect.
  - Store the history in memory per `conversation_id` and append it to
    `out/<run>/ai/chats/<id>.jsonl`, as in data-model.md Conversation.
- [X] T014 [US2] Implement `pipe_analysis/server.py` and `cli.py serve --out DIR [--host] [--port]`,
  exactly as in [contracts/api.md](contracts/api.md).
  - Endpoints: `GET /api/run`, `GET /api/defects/{id}`, `GET /api/frames/{id}`,
    `POST /api/defects/{id}/opinion`, `POST /api/whatif` and `POST /api/chat` (SSE).
  - `ThreadingHTTPServer`, CORS `*` and `api_version: "1"` on every JSON response.
  - Opinions are written back into the served `defects.json`.
  - Without credentials, return `status: "unavailable"` and an `error` event.
- [X] T015 [US2] Write `tests/test_ai_whatif.py`.
  - On fake run B, `rules.span_repair_deg = 130` gives D-002 urgent → plan_repair and the pipe
    urgent → plan_repair.
  - An unknown key gives an error.
  - `defects.json` and `thresholds.toml` are unchanged.
- [X] T016 [US2] Write `tests/test_server.py` with `FakeAI`. Start the server on a free port in a
  thread, then check:
  - `GET /api/run`;
  - `POST /api/whatif`;
  - the `POST /api/chat` stream yields `tool_call` → `tool_result` → `text` → `done`.
- [X] T017 [US2] Live check with the real key. Run quickstart §2 and ask the two reference
  questions. Save the transcripts to `specs/002-ai-expert/contracts/examples/` (replacing the
  hand-written example if the real one is clearer). Tune the prompt or the tool summaries until
  both answers are correct. Then send `contracts/api.md` and the examples to the UI teammate.

**Checkpoint R1**: the UI teammate can integrate the opinion and chat features against
`serve --out out/demo/run_B`. Commit.

---

## Round 2: "Recover the escalations" (US3)

### Phase 5: User Story 3, AI pipe centre + evaluation (P3)

**Goal**: frames without a detected centre get an AI-suggested centre, and their defects get a
provisional rule status. Honest accuracy numbers are reported.

**Independent test**: quickstart §3 on the Roboflow frames. The recovered escalations are at
least half (SC-004), all marked provisional, and `eval.md` exists (SC-005).

- [ ] T018 [US3] Implement `pipe_analysis/ai/centre.py` (research R8).
  - **Ask**: `ask_centre(frame, client, cfg) -> CentreSuggestion` (data-model.md
    CentreSuggestion; JSON schema `{view, axis_x, axis_y, note}`).
  - **Apply**: `apply_centre(result, frame, suggestion, cfg)`. If `view == tunnel` and both
    coordinates are in [0, 1]:
    - set data-model.md `Frame.center_xy`, `Frame.center_source = ai_suggested`,
      `Frame.ai_view` and `Frame.ai_centre_note`;
    - re-decode the frame's masks and re-measure with the unchanged `geometry.measure`;
    - re-rate with `rules.rate`;
    - on each re-rated defect set data-model.md `Defect.provisional = true`,
      `Defect.position_source = ai_suggested` and `Defect.original_reason`, and append
      "; position from AI-suggested pipe centre — confirm" to the reason.
  - For `close_up`, re-rate as a close-up.
  - Otherwise keep the escalation and add "AI could not locate the pipe centre" to
    `Frame.ai_centre_note`.
- [ ] T019 [US3] Run the centre step in `pipe_analysis/pipeline.py` **before** opinion selection,
  only with `--ai`.
  - Add data-model.md `PipeSummary.ai_summary.provisional_count` and
    `PipeSummary.ai_summary.escalations_recovered` in `pipe_analysis/summary.py`.
  - The pipe reason says when provisional defects drive the pipe status.
- [ ] T020 [US3] Implement `pipe_analysis/ai/evaluate.py` and `cli.py ai-eval --out DIR`
  (data-model.md EvaluationReport).
  - **Centre error**: on ≤ `eval_max_frames` frames where the detector found a centre, sampled
    with `eval_seed`, report the median and P90 in px and relative to the image diagonal.
  - **Class agreement**: on crops of labelled annotations, stratified by class, give a per-class
    table.
  - Write `out/<run>/ai/eval.json` and `eval.md`. Everything is cached.
- [ ] T021 [US3] Write `tests/test_ai_centre.py` with `FakeAI` on a synthetic tunnel frame whose
  detector centre is blanked out.
  - A good fake point gives a provisional status with the suffix and a clock within ±1 h of the
    planted one.
  - `cannot_tell` keeps the escalation and adds the note.
  - A point outside [0, 1] is rejected.
- [ ] T022 [US3] Run quickstart §3 on `Annotation.v1i.coco` (all 593 frames, `--coarse-masks --ai`)
  and `ai-eval`. Copy the recovered-escalation count and the eval numbers into
  `data/real/NOTES.md` under "AI pipe centre", whatever they are.

**Checkpoint R2**: the "recovered escalation" moment works on one chosen real frame, and the
numbers are in NOTES.md. Commit.

---

## Round 3: Demo polish

- [ ] T023 [P] Draw the AI verdict and suggested status next to the rule status in
  `pipe_analysis/render.py` `render_annotated()` (FR-011), e.g. `AI: disagree → monitor`. Mark
  provisional defects with a dashed outline.
- [ ] T024 Run the analysis on the 1–2 curated videos (COCO + `run.json` + frames from the
  segmentation teammate) with `--ai --ai-cache-dir data/ai_cache` (quickstart §4). Fix whatever
  breaks for these inputs only, and commit `data/ai_cache/` so the pitch runs offline.
- [ ] T025 [P] Add an "AI expert" section to `README.md`: what it does in 3 lines, `.env` key,
  `analyze --ai`, `serve`, a link to `specs/002-ai-expert/contracts/api.md`, and "statuses come from
  the rules".
- [ ] T026 Final check (SC-006, SC-007):
  - `pytest`;
  - `demo` with AI off gives the 001 behaviour;
  - `demo --ai` twice gives byte-identical output;
  - `serve` works with the UI teammate's screen;
  - rehearse the two pitch moments within 60 s.

**Checkpoint R3**: both demo moments are pitch-ready in the shared UI.

---

## Later (if time), not needed for the demo

- [ ] T027 A bare debug chat page `pipe_analysis/static/debug.html` served by `server.py`
  (FR-027 allows it), in case the UI is late.
- [ ] T028 Switch the model to Claude Opus 5.5 via `[ai] model` and compare the opinion quality on
  the demo defects.
- [ ] T029 CLIP similar-case search (separate feature).

---

## Dependencies & Execution Order

- **Setup → Foundational**: T001 → T002 ∥ T003 → T004. T002 and T003 touch different files.
- **US1** (T005–T010) needs T003 and T004. T005 ∥ T006, then T007 → T008 → T009 → T010.
- **US2** (T011–T017) needs T004 for the defects.json fields. T011 can start right after T004, in
  parallel with US1. T012 needs T011. T013 needs T003 and T012. T014 needs T007 (opinion
  endpoint) and T013. T015 ∥ T016 after T014.
- **US3** (T018–T022) needs T003, T006 (case-file images) and T007 (to share the request path).
  It is independent of US2.
- **Polish** (T023–T026) after R1, and after R2 for the "recovered escalation" moment.

## Parallel Examples

- After T004: T005 ∥ T006 ∥ T011 (select, casefile and whatif are separate modules).
- After T014: T015 ∥ T016.
- Round 3: T023 ∥ T025.

## Implementation Strategy

One `/speckit-implement` call per round:

1. `/speckit-implement Round 1` delivers opinions + chat + API on fake run B. **This is the MVP**:
   US1 alone after T010 is already demoable.
2. `/speckit-implement Round 2` delivers the AI centre and honest numbers on the real frames.
3. `/speckit-implement Round 3` covers the curated videos, the offline cache and the rehearsal.

Commit after each round. If time runs out after Round 1, the "Ask the expert" moment alone is a
complete pitch.

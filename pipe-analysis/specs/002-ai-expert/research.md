# Research: AI Expert

All decisions for [plan.md](plan.md). There are no open NEEDS CLARIFICATION items.

## R1. Model and API surface

- **Decision**: Claude Sonnet 5.5 (`claude-sonnet-5-5`) through the official Python SDK `anthropic`
  1.x, on the Messages API.
  - Thinking is adaptive (on by default for this model; we do not send `thinking`). Depth is
    controlled with `output_config.effort`. The default is `high`, and the levels are recalibrated
    from Sonnet 5, so we set them explicitly:
    - opinion and centre: `high`;
    - chat with tools: `medium`.
  - Images go in as base64 `image` content blocks (PNG).
  - Server-side refusal fallback is enabled by default (`betas=["server-side-fallback-2026-07-01"]`,
    `fallbacks="default"`). Requests therefore go through `client.beta.messages.*`.
- **Rationale**: one model for vision, structured output and tool use. The developer chose Sonnet
  (decided 2026-11-28; the team's Meta/Llama credits turned out to be unusable). Sonnet is fast
  enough for live chat, and effort is the cost/latency knob.
- **Alternatives considered**:
  - Claude Opus 5.5: stronger judgement but slower and pricier. It is a one-line config change
    (`[ai] model`).
  - Meta Llama via the teammate's key: the key was rejected by `api.llama.com` (401) and its
    provider is unknown. The `AIClient` interface keeps a later swap possible.
  - CLIP: local and free, but it cannot explain or chat. It is kept for a possible later feature.

## R2. Structured second opinion

- **Decision**: structured outputs via `output_config.format` with a JSON schema generated from a
  pydantic model (`AIOpinionModel`). The response is re-validated with pydantic, and enum values
  are normalised (unknown values become `other` / `null`, raw text kept).
  - The schema deliberately has **no numeric confidence field** (Constitution II).
  - `verdict = cannot_tell` is a first-class value.
- **Rationale**: guarantees parseable JSON. Validation still catches semantic problems such as a
  `disagree` verdict without a reason.
- **Alternatives considered**: free-text plus regex parsing, which is fragile; a forced tool call,
  which returns a 400 on Sonnet 5.5.

## R3. Chat loop

- **Decision**: a manual streaming tool loop with `client.beta.messages.stream(...)` (needed for
  `fallbacks`).
  - Tools are declared with `strict: true`.
  - Each turn's text deltas and tool calls are converted into our own event stream
    (`text` / `tool_call` / `tool_result` / `frame` / `done` / `error`).
  - Tool inputs are tiny (an id, a filter, a few thresholds), so `eager_input_streaming` stays off.
  - The loop stops on `end_turn` / `refusal`, with a cap of 8 tool rounds.
  - Conversation history is kept in memory per conversation id and appended to
    `out/<run>/ai/chats/<id>.jsonl`.
- **Rationale**: we need to forward tool steps to the UI as they happen. A manual loop over the
  stream exposes exactly that and keeps us off the beta Tool Runner's streaming quirks.
- **Alternatives considered**:
  - SDK Tool Runner: less code, but per-step events and history mirroring are harder with streaming.
  - Claude Managed Agents: Anthropic would host the loop and a sandbox, but our tools are
    in-process calls on local analysis data. It is beta and bills session runtime, and the UI
    needs low latency. Not worth it for a local demo.

## R4. HTTP interface: stdlib server + SSE

- **Decision**: `http.server.ThreadingHTTPServer` with a small router.
  - JSON for reads and the opinion request.
  - `text/event-stream` (Server-Sent Events) for chat.
  - `Access-Control-Allow-Origin: *` for the UI dev server.
  - Binds to `127.0.0.1` by default; `--host 0.0.0.0` for LAN.
- **Rationale**: no new dependency (Constitution V). SSE is one-way streaming that every browser
  supports via `fetch` + `ReadableStream`. Chat requests are POST, so the UI reads the stream with
  `fetch`, not `EventSource` (example in [contracts/api.md](contracts/api.md)).
- **Alternatives considered**:
  - FastAPI/uvicorn: nicer, but two or more dependencies.
  - WebSocket: bidirectional, which we do not need.
  - Polling: worse UX for streaming text.

## R5. Cache and repeatability

- **Decision**: cache key = sha256 over
  `(request_type, prompt_version, model, effort, facts JSON with sorted keys, sha256 of each image)`.
  - The cache lives at `out/<run>/ai/cache/<key>.json` and holds the validated answer plus `usage`.
  - `--ai-cache-dir` lets the demo cache live in `data/ai_cache/`, committed for an offline pitch.
  - Chat is **not** cached: it is interactive. The demo script relies on cached opinions and live
    chat, with a recorded transcript as the fallback.
- **Rationale**: SC-006 (byte-identical reruns) and cheap rehearsals.

## R6. Selection: borderline band

- **Decision**: a defect is selected if any of these hold:
  - `status == escalate`;
  - any ladder rule's measured value lies within `±borderline_band × threshold` of a threshold,
    for span, width, arms, cluster, close-up length or longitudinal mm, using the thresholds of
    rules that are switched on;
  - the defect is requested explicitly.
  - Order: escalate first, then distance to the threshold. Cut at `max_opinions_per_run`.
- **Rationale**: FR-005 and FR-012. The band reuses the same thresholds as the rules, so there is
  no second source of truth.

## R7. Case file content

- **Decision**:
  - **Images**, all PNG and downscaled to ≤ 1024 px on the long side:
    - (1) the annotated best frame;
    - (2) an unannotated crop around the mask bbox with a 30% margin;
    - (3) up to `neighbour_frames` other observation frames (run mode).
  - **Facts JSON**: defect id, class, view, measurements from `geometry`, `fired_rules` with
    thresholds and the note "team assumption, not a standard", frame quality, `center_note`,
    `change`, and 001 `limitations`.
  - **System prompt**: the role (second-opinion reviewer for a non-expert operator), the rules
    (never claim certainty, `cannot_tell` is fine, no probabilities, statuses are advisory) and the
    class definitions (crack / joint / root / debris / deposit / other).
- **Rationale**: the model sees what an inspector would see plus exactly why the rules decided.

## R8. AI pipe centre

- **Decision**:
  - One request per frame without a centre that holds defects. The answer schema is
    `{view: tunnel|close_up|manhole|other|cannot_tell, axis_x: 0..1 | null, axis_y: 0..1 | null,
    note}`.
  - The point is checked to be inside the image (0–1).
  - For tunnel views: `frame.center_xy = (axis_x·W, axis_y·H)`, `center_source = "ai_suggested"`,
    then re-measure via `geometry.measure`, then `rules.rate`. Then:
    - `provisional = true`;
    - `original_reason` = the previous escalate reason;
    - the reason gets the suffix "; position from AI-suggested pipe centre — confirm".
  - For close-up: view = `close_up`, re-rated as a close-up.
- **Evaluation**: frames where the 001 detector found a centre (at most 150, sampled with a fixed
  seed) are sent through the same request. We report the median and P90 of the Euclidean error,
  in px and as a share of the image diagonal. For class agreement, crops of labelled annotations
  (at most 150, stratified by class) go through the opinion schema (`seen_class` only), with a
  per-class table. Results are written to `out/<run>/ai/eval.json` and `eval.md`.
- **Rationale**: FR-020 to FR-024 and SC-005. VLM point accuracy is unknown, so we measure it
  instead of claiming it.

## R9. Failure handling

- **Decision**: every AI call is wrapped.
  - Missing credentials, a network error, timeout, 429/5xx after SDK retries, a refusal or invalid
    output give `status: "unavailable"` with a short reason.
  - The analysis never fails because of the AI.
  - `[ai] enabled = false` or no `--ai` flag gives `"not_requested"`.
  - Authentication resolves through the SDK's default chain (`ANTHROPIC_API_KEY` or an
    `ant auth login` profile).
  - `ANTHROPIC_API_KEY` may live in `pipe-analysis/.env` (gitignored). A 10-line stdlib loader in
    `ai/client.py` reads it into the environment if the variable is not already set (no
    `python-dotenv`). The key is never logged or written to outputs.
- **Rationale**: FR-003 and Constitution VI.

## R10. Contract versioning

- **Decision**: `schema_version` becomes `"1.1"`.
  - New optional fields: `defect.ai_opinion`, `defect.provisional`, `defect.position_source`,
    `defect.original_reason`, `frame.center_source`, `pipe.ai_summary`, `artifacts.images_dir`.
  - Old readers ignore unknown fields. `load_previous` already accepts any 1.x.
  - The API has its own version, `api_version: "1"`, in every JSON response.
- **Rationale**: Constitution IV and FR-009.

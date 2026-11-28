# Data Model: AI Expert

Builds on [001 data-model](../001-defect-analysis/data-model.md). All additions are **optional**.
A `defects.json` 1.1 without AI is identical to 1.0 except for `schema_version` and the
`ai_summary: null` field.

## Enumerations

| Name | Values |
| --- | --- |
| `AIVerdict` | `agree`, `disagree`, `cannot_tell` |
| `AIStatus` (of a request) | `done`, `not_requested`, `unavailable`, `skipped_limit`, `no_image` |
| `SeenClass` | `crack`, `joint`, `root`, `debris`, `deposit`, `other` |
| `AIView` | `tunnel`, `close_up`, `manhole`, `other`, `cannot_tell` |
| `PositionSource` | `detected`, `input`, `ai_suggested` |
| `ChatEventType` | `text`, `tool_call`, `tool_result`, `frame`, `done`, `error` |

## AIOpinion (`Defect.ai_opinion`)

| Field | Type | Rules |
| --- | --- | --- |
| `status` | AIStatus | always set when the AI step ran; `not_requested` otherwise |
| `status_note` | str \| null | reason for `unavailable` / `skipped_limit` / `no_image` |
| `verdict` | AIVerdict \| null | null unless `status = done` |
| `suggested_status` | Status \| null | one of the five 001 statuses, or null ("none") |
| `seen_class` | SeenClass \| null | unknown model output → `other`, raw kept in `raw_unparsed` |
| `findings` | str[] | 1–6 short sentences |
| `disagreement_reason` | str \| null | **required** when `verdict = disagree` |
| `human_checks` | str[] | ≥ 1 when `status = done` |
| `label` | str | constant `"AI second opinion — not a decision"` |
| `model` | str | e.g. `claude-sonnet-5-5` (from config) |
| `origin` | `fresh` \| `cached` | |
| `selected_because` | str | e.g. `"escalate"`, `"borderline: span 84° vs 90° threshold"`, `"requested"` |
| `case_file_key` | str | sha256 (cache key) |
| `raw_unparsed` | object \| null | only when normalisation changed a value |

No field holds a probability, confidence or score (Constitution II).

## Defect additions

| Field | Type | Rules |
| --- | --- | --- |
| `ai_opinion` | AIOpinion \| null | null when the AI step did not run at all |
| `provisional` | bool | true only for AI-centre re-ratings |
| `position_source` | PositionSource | `ai_suggested` ⇒ `provisional = true` |
| `original_reason` | str \| null | the escalate reason before AI-centre re-rating |

Rule: `status` / `reason` are those of the 001 rules. For provisional defects the reason ends with
`"; position from AI-suggested pipe centre — confirm"`.

## Frame additions

| Field | Type | Notes |
| --- | --- | --- |
| `center_source` | PositionSource \| null | `ai_suggested` when the centre came from the AI |
| `ai_view` | AIView \| null | AI-suggested view type (US3) |
| `ai_centre_note` | str \| null | model note or `"AI could not locate the pipe centre"` |

## PipeSummary addition: `ai_summary`

| Field | Type |
| --- | --- |
| `counts` | {agree, disagree, cannot_tell, not_requested, unavailable, skipped_limit, no_image: int} |
| `disagreements` | [{defect_id, rule_status, suggested_status}] |
| `provisional_count` | int |
| `escalations_recovered` | int (centre-not-found escalations turned into provisional ratings) |
| `model` | str |

`pipe.reason` mentions provisional defects if any of them drive the pipe status.

## CaseFile (internal, persisted under `ai/casefiles/<key>.json` for transparency)

| Field | Type |
| --- | --- |
| `key` | sha256 |
| `request_type` | `opinion` \| `centre` \| `eval_class` |
| `defect_id` / `frame_id` | str |
| `images` | [{role: annotated_best \| crop \| neighbour \| frame, path, sha256}] |
| `facts` | object (measurements, fired rules + thresholds + "team assumption", quality, centre note, change, limitations) |
| `prompt_version` | str |

## CentreSuggestion (`ai/centre/<frame>.json`)

`{frame_id, view: AIView, axis_x: 0..1|null, axis_y: 0..1|null, note, applied: bool,
defects_rerated: [ids], case_file_key}`. Applied only if `view = tunnel` and both coordinates are
in [0, 1].

## WhatIfResult (returned by the chat tool and the API, never stored as official)

| Field | Type |
| --- | --- |
| `overrides` | {`<group>.<key>`: number} (only `[rules]` keys allowed) |
| `changed` | [{defect_id, old_status, new_status, new_reason}] |
| `unchanged_count` | int |
| `pipe_status` | {old, new} |
| `note` | constant "what-if only — stored results and config unchanged" |

Validation: unknown keys or non-numeric values → error, nothing re-rated.

## Conversation (`ai/chats/<conversation_id>.jsonl`)

`conversation_id`, `scope` (`run` \| `defect:<id>`), `created`, `messages` (as sent to the model),
`events` (ChatEvent list). In memory while the server runs; the JSONL is for the record.

## ChatEvent (SSE payload, see [contracts/api.md](contracts/api.md))

| type | data |
| --- | --- |
| `text` | `{delta: str}` |
| `tool_call` | `{id, name, input}` |
| `tool_result` | `{id, name, summary: str, ok: bool}` |
| `frame` | `{frame_id, defect_id?, url, kind: original \| annotated \| crop}` |
| `done` | `{conversation_id, cited_defects: [ids], tool_rounds: int}` |
| `error` | `{message}` |

## EvaluationReport (`ai/eval.json` + `ai/eval.md`)

`{dataset, model, centre: {frames, median_px, p90_px, median_rel, p90_rel},
classes: [{label, n, agree, share}], overall_class_agreement, created}`.

## Config: `[ai]` group in `config/thresholds.toml`

`enabled`, `model`, `effort_opinion`, `effort_chat`, `borderline_band` (0.15), `max_opinions_per_run`
(20), `neighbour_frames` (2), `image_max_px` (1024), `crop_margin` (0.3), `timeout_s` (90),
`concurrency` (4), `chat_max_tool_rounds` (8), `eval_max_frames` (150), `eval_seed` (42),
`prompt_version`. Each one is marked `# ASSUMPTION`. `config.py` REQUIRED is extended so that
unknown or missing keys are still rejected.

## State flow

```text
Defect (001, rated) → [frame has no centre] → CentreSuggestion → re-measured → rated (provisional)
                    → select? → CaseFile → cache hit | model call → validate → AIOpinion
Chat: question → (tool_call → tool_result)* → text … → done
```

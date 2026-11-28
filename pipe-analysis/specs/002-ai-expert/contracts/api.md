# Pipe Analysis API (for the shared UI), v1

This is the local HTTP API of `python -m pipe_analysis serve`. All JSON responses include
`"api_version": "1"`. CORS is open (`*`). The default base URL is `http://127.0.0.1:8765`.

**Statuses come from the rules. Everything under `ai_opinion` is an AI second opinion, not a
decision.** Show its `label`, and never show it as a percentage.

## Start

```bash
.venv/bin/python -m pipe_analysis serve --out out/demo/run_B [--port 8765] [--host 127.0.0.1]
```

The server works without AI credentials. In that case opinion requests return
`status: "unavailable"` and chat returns an `error` event.

## Endpoints

### `GET /api/run`

Returns the full `defects.json` (schema 1.1) of the served run: the `pipe` summary, `defects`,
`frames` and `previous_only`. Each defect may carry `ai_opinion`
([schema](ai-opinion.schema.json)), `provisional`, `position_source` and `best_bbox_px`
(`[x, y, w, h]` of the mask on the best frame, for drawing a highlight).

### `GET /api/defects/{defect_id}`

Returns one defect object, as in `defects.json`. Unknown id → `404 {"error": "defect not found"}`.

### `GET /api/frames/{frame_id}?kind=original|annotated|crop&defect={defect_id}`

Returns `image/png`.

- `original` is the frame image.
- `annotated` is the 001 annotated best frame, with the AI label if present.
- `crop` needs `defect`.

`frame_id` is URL-encoded as in `defects.json`.

### `POST /api/defects/{defect_id}/opinion`

Body: `{"refresh": false}`. Optional; `refresh: true` ignores the cache.

Response `200`: an `ai_opinion` object ([schema](ai-opinion.schema.json),
[example](examples/opinion.example.json)). It is also written into the served `defects.json`.

A fresh call takes about 5–20 s, a cached one returns instantly. Show a spinner.

### `POST /api/whatif`

Body: `{"overrides": {"rules.span_repair_deg": 130}}`

Response: `WhatIfResult` ([data-model](../data-model.md#whatifresult-returned-by-the-chat-tool-and-the-api-never-stored-as-official)).
Stored results are not changed. This is the same function the chat uses, so the UI can offer
threshold sliders too.

### `POST /api/chat` (streaming)

Body:

```json
{"conversation_id": null, "scope": "defect:D-004", "message": "Why was this escalated?"}
```

- `conversation_id`: null starts a new conversation; pass the id from `done` to continue.
- `scope`: `"run"` (whole pipe) or `"defect:<id>"`.

Response: `text/event-stream`. Each event looks like this:

```text
event: <type>
data: <json>

```

| `event` | `data` | UI hint |
| --- | --- | --- |
| `text` | `{"delta": "…"}` | append to the assistant bubble |
| `tool_call` | `{"id", "name", "input"}` | show a small step chip, e.g. "looking up D-002…" |
| `tool_result` | `{"id", "name", "summary", "ok"}` | mark the chip done; show `summary` on hover |
| `frame` | `{"frame_id", "defect_id", "url", "kind"}` | show the image inline (`url` is relative to the base URL) |
| `done` | `{"conversation_id", "cited_defects", "tool_rounds"}` | end of answer; keep the id for the next message; highlight `cited_defects` in the list |
| `error` | `{"message"}` | show it and end the bubble |

Full example: [examples/chat-stream.example.txt](examples/chat-stream.example.txt) (shortened by hand).
Real streams recorded against `claude-sonnet-5-5` on fake run B:
[chat-stream.live-worst.txt](examples/chat-stream.live-worst.txt) ("What is the worst defect and why?") and
[chat-stream.live-whatif.txt](examples/chat-stream.live-whatif.txt) (follow-up "What if the repair threshold
were 130°?"). Real `text` events are small deltas (a few words each), so append them as they come.

`tool_call.input` is shown exactly as the model sent it. For `what_if` it is a list,
`{"overrides": [{"key": "rules.span_repair_deg", "value": 130}]}`, while `POST /api/whatif` takes the
object form shown below.

Reading the stream in the browser (POST, so use `fetch` rather than `EventSource`):

```js
const res = await fetch(`${BASE}/api/chat`, {
  method: "POST", headers: {"Content-Type": "application/json"},
  body: JSON.stringify({conversation_id, scope: "run", message}),
});
const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
let buf = "";
for (;;) {
  const {value, done} = await reader.read();
  if (done) break;
  buf += value;
  let i;
  while ((i = buf.indexOf("\n\n")) >= 0) {
    const block = buf.slice(0, i); buf = buf.slice(i + 2);
    const type = block.match(/^event: (.*)$/m)?.[1];
    const data = JSON.parse(block.match(/^data: (.*)$/m)?.[1] ?? "{}");
    handle(type, data);          // see table above
  }
}
```

## Errors

| Code | Body | When |
| --- | --- | --- |
| 400 | `{"error": "…"}` | bad JSON, unknown what-if key, bad scope |
| 404 | `{"error": "…"}` | unknown defect / frame |
| 200 + `status: "unavailable"` | opinion object | the AI is down or no credentials (not an HTTP error: the analysis is fine) |

## Versioning

- `api_version` is bumped on breaking changes to endpoints or events.
- `defects.json` follows its own `schema_version` (1.1 adds only optional fields).

# UI testing: AI expert (second opinion + chat)

How to run the pipe-analysis backend on one laptop next to the shared UI, and two ready test scenarios.
Full API contract: [specs/002-ai-expert/contracts/api.md](specs/002-ai-expert/contracts/api.md).

**Rule for the UI:** statuses (`ok / monitor / plan_repair / urgent / escalate`) come from the rules.
Everything under `ai_opinion` and in the chat is an **AI second opinion — not a decision**. Show its
`label` and never show it as a percentage.

## 1. One-time setup (after `git pull`)

```bash
cd pipe-analysis
uv venv .venv --python 3.11            # or: python3.11 -m venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env    # key from the team (never commit .env)
```

## 2. Start the backend (one command)

```bash
.venv/bin/python -m pipe_analysis ui-demo
```

It builds the demo inspection (pipe PIPE-DEMO-01, run 2026 compared with 2025), prepares the AI second
opinions for the two scenarios (the first run takes ~30 s, after that answers come from the cache), and serves:

- API: `http://localhost:8765` (CORS open, so the UI dev server can call it from any port)
- `--port 9000` to change the port; `--ai-fake` for canned answers without key or network (chat answers
  are placeholders then); `--no-serve` to only prepare the data.

Quick check: open <http://localhost:8765/api/run> in a browser. You should see JSON.

## 3. What the UI calls

| UI element | Request |
| --- | --- |
| Defect list + pipe status | `GET /api/run` → `pipe`, `defects[]` |
| Defect photo with annotations | `<img src="http://localhost:8765/api/frames/B_frame_0028.png?kind=annotated">` (`best_frame` of the defect; also `kind=original`, `kind=crop&defect=D-002`) |
| "Ask the expert" button | `POST /api/defects/D-002/opinion` body `{}` → `ai_opinion` (5–20 s fresh, instant cached; show a spinner) |
| Chat about a defect | `POST /api/chat` body `{"scope": "defect:D-002", "message": "...", "conversation_id": null}` → event stream; keep `conversation_id` from `done` for follow-ups. JS reader in api.md |
| Threshold slider ("what if") | `POST /api/whatif` body `{"overrides": {"rules.span_repair_deg": 130}}` |

Chat stream events: `text` (append to the bubble), `tool_call` / `tool_result` (small step chips,
e.g. "looking up D-002…"), `frame` (show the image at `url`), `done`, `error`.

## 4. Test scenarios

Each scenario = one photo with segmentation + rule comments, the stored AI opinion, and two questions
asked in one conversation. Run from a second terminal while `ui-demo` is running:

```bash
.venv/bin/python scripts/scenario.py 1
.venv/bin/python scripts/scenario.py 2
```

Or ask your own question: `.venv/bin/python scripts/ask.py D-002 "your question"` (`--conv <id>` to continue).
Live answers vary in wording; the facts (ids, numbers, statuses) must match the expected column.

### Scenario 1: urgent crack (D-002)

![D-002 annotated](docs/ui-scenarios/scenario-1_D-002_annotated.png)

- Photo: `B_frame_0028.png` → `/api/frames/B_frame_0028.png?kind=annotated`
- Red arc = crack outline in status colour; green cross = detected pipe centre; label "D-002 URGENT 3h 126deg";
  footer = rule reason.
- Rules: **URGENT**: circumferential crack spanning 126° ≥ 90° (plan repair), raised one level because it grew
  25% since 2025 (101° → 126°).
- AI second opinion: **agree**. It is a thin continuous circumferential crack (1–5 o'clock). The AI suggests
  checking that it is not a joint or an artefact and comparing with the 2025 footage.

| Question (scope `defect:D-002`) | Expected |
| --- | --- |
| Look at the photo of this defect. Is it really a crack, and why is it urgent? | calls `view_frame` (photo appears in chat); D-002 at 7.0 m, 3 o'clock; 126° ≥ 90° plus growth 25% ≥ 20% gives urgent; thresholds are team assumptions |
| What would change if the repair threshold were 130°? | calls `what_if`: D-002 urgent → plan_repair, pipe urgent → plan_repair, other 3 unchanged, nothing stored |

Recorded live answer: [docs/ui-scenarios/scenario-1.transcript.txt](docs/ui-scenarios/scenario-1.transcript.txt)

### Scenario 2: borderline crack (D-003)

![D-003 annotated](docs/ui-scenarios/scenario-2_D-003_annotated.png)

- Photo: `B_frame_0040.png` → `/api/frames/B_frame_0040.png?kind=annotated`
- Rules: **PLAN_REPAIR**: relative width 0.033 ≥ 0.03 (just above the threshold) and a branching crack with
  3 arms ≥ 3. New since 2025.
- AI second opinion: **agree**. It sees a Y-shaped crack with three arms on the lower-left wall. The AI notes that
  the width is only just above the team's threshold and should be checked by eye.

| Question (scope `defect:D-003`) | Expected |
| --- | --- |
| Look at the photo. The width is only just above the repair threshold — is plan repair justified, and what should I check by eye? | D-003 at 10.0 m, 7 o'clock, new; width 0.033 vs 0.03 **and** 3 arms ≥ 3, both plan repair; concrete checks on the frame |
| What if the width repair threshold were 0.035? | calls `what_if`: **nothing changes**. D-003 stays plan_repair because the branching rule (3 arms) still fires. A good honesty test: the AI must not invent a downgrade |

Recorded live answer: [docs/ui-scenarios/scenario-2.transcript.txt](docs/ui-scenarios/scenario-2.transcript.txt)

## 5. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `server not reachable` | `ui-demo` (or `serve`) is not running, or wrong port |
| chat `error` event "AI unavailable: no AI credentials" | `.env` with `ANTHROPIC_API_KEY` missing in `pipe-analysis/` |
| browser blocks requests from a deployed https UI | run the UI locally (`npm run dev` etc.); http://localhost is fine |
| opinion `no_image` | rerun `ui-demo` (the run folder is older than the current code) |

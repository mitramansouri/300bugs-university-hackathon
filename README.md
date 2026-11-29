# PipeScout

![PipeScout: a $15 expert for every pipe video](assets/pipescout-cover.png)

**A $15 expert for every pipe video.** PipeScout turns sewer CCTV footage into an explained
decision, so an operator without an inspector's certificate can do the first review. It finds the
cracks, rates how serious each one is, and explains the results in plain words.
*Rules decide, AI advises.*

300bugs · AAU Hackathon 2026 · University Challenge

- [Why PipeScout](#why-pipescout)
- [What you get](#what-you-get)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Crack detector](#crack-detector)
- [Crack rating engine](#crack-rating-engine)
- [Assistant](#assistant)
- [Tests](#tests)
- [Project layout](#project-layout)

## Why PipeScout

Today, certified people watch every metre of sewer video and code every crack by hand:

| | |
|---|---|
| **400 km** | of sewer that one UK utility surveys by CCTV each year, coded by hand |
| **£1 m+** | spent on that every year, for about 1 % of its network |
| **200+** | defect codes an inspector has to learn; the certification course alone costs about €1,500 |

That makes the first look at every video slow and expensive, and it waits for a scarce expert.

PipeScout does the first pass instead. You upload the video and get back every crack located on
the pipe, a status for each one and for the whole pipe, and the reason behind each status. The
statuses come from transparent rules in one config file, so the same video always gets the same
result. The AI assistant explains them in plain words and answers follow-up questions, but it never
changes a status.

**Who it's for:** operators at CCTV contractors and utilities. They review the results, and the
cracks marked "needs expert review" go to a certified inspector.

<sub>Sources: Wessex Water Marketplace, "Bringing AI to sewer scanning" (400 km/yr, £1 m+, 35,000 km
network) · DWA inspector course fees (DIN EN 13508-2 / DWA-M 149-2).</sub>

## What you get

- **Side-by-side videos:** the original footage next to the same footage with cracks highlighted,
  always in sync.
- **Timeline:** one mark per crack, coloured by severity, with the time each crack is first seen.
  Click a mark or a time to jump there.
- **Pipe verdict:** one overall status for the pipe, with the reason.
- **Crack details:** cracks grouped by severity (urgent repair, needs expert review, plan a repair,
  keep an eye on it, OK). Each crack has a photo, its distance from the start, spread, length and
  detection confidence.
- **Ask AI:** a chat assistant that answers questions about the selected crack or the whole pipe.

## Quick start

Prerequisites: Python 3.12 and Node 22. Use two terminals.

```bash
# 1) Backend  (http://localhost:8010)
cd backend
python -m venv .venv
.venv\Scripts\activate              # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # macOS/Linux: cp .env.example .env
python scripts/import_demo.py       # once: builds the demo inspection from samples/
uvicorn app.main:app --reload --port 8010

# 2) Frontend  (http://localhost:5173)
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and choose **Try the demo**, or drop a pipe video (MP4, MOV, AVI or MKV,
up to 2 GB) to start an analysis. Distances along the pipe are estimates taken from the video.

**Frontend only, without Python:** `npm run dev:mock` serves the demo from `frontend/src/mocks` and
`frontend/public/mock`.

**Another port:** the backend uses 8010 because Docker Desktop often holds 8000. To change it, start
uvicorn with `--port N` and the frontend with `PIPESCOUT_API_URL=http://localhost:N npm run dev`.

## Configuration

All settings live in `backend/.env`. The file is gitignored; copy it from
[backend/.env.example](backend/.env.example) and never commit real keys.

| Setting | What it does |
|---|---|
| `ANTHROPIC_API_KEY` | Turns on the chat assistant. Without it, the chat answers with a short summary built from the crack data. |
| `PIPESCOUT_MODEL` | Crack detector: `mock` (built-in stand-in, default), `real` (your model in `backend/model_slot/`) or `sam3` (SAM 3.1 in the cloud). |
| `META_API_KEY` | Needed only for `PIPESCOUT_MODEL=sam3`. |
| `CHAT_MODEL` | Claude model for the assistant (default `claude-opus-5-5`). |

## Architecture

```
Browser: React + Vite + TypeScript (:5173)
  start screen · results (videos, timeline, crack details) · Ask AI · crack detector · help
        │  REST (JSON, file uploads) + video files with HTTP Range (for seeking)
        ▼
FastAPI backend (:8010)
  api/       inspections, model, chat ───────────────► Claude API (chat only)
  jobs.py    one background worker; the UI polls progress
  pipeline/  1 video_io   decode, sample frames, re-encode to H.264
             2 run_model  crack detector (model_slot/) ─► Meta SAM 3.1 (only if PIPESCOUT_MODEL=sam3)
             3 overlay    draw the crack masks → processed video
             4 analysis   rating engine (pipe-analysis/): status per crack, pipe verdict
             5 assemble   distance along the pipe, photos, sections → inspection.json
        ▼
data/inspections/<id>/   input/, original.mp4, processed.mp4, frames/, analysis/,
                         inspection.json (what the UI loads), status.json
```


**API**

| Method | Path | What |
|---|---|---|
| GET | `/api/health` | backend is up |
| GET / POST | `/api/model`, `/api/model/test` | detector status; run the detector on a test image |
| POST | `/api/inspections`, `/api/inspections/import` | start an analysis; import processed results |
| GET | `/api/inspections`, `/api/inspections/{id}/status`, `/api/inspections/{id}` | list, progress, result |
| GET | `/files/{id}/...` | videos and crack photos |
| POST | `/api/chat` | ask the assistant |

## Crack detector

- Frames arrive downscaled so the longest side is at most `MODEL_MAX_SIDE` (512), about 5 per second
  of video (`MODEL_FPS`), from one thread. Return the mask at the input's size.
- A pixel is crack when `mask >= 0.5`; a frame has a crack when `score >= 0.5` and at least 0.2 % of
  its pixels are crack. Thresholds are in `backend/app/config.py`.
- Check it with **Test model** on the Crack detector screen, and measure speed with
  `python scripts/bench_model.py path/to/video.mp4`. If it is too slow, lower `MODEL_FPS` or
  `MODEL_MAX_SIDE` in `backend/.env`, or process the video elsewhere and import the results.

**SAM 3.1 (cloud).** Set `PIPESCOUT_MODEL=sam3` and `META_API_KEY`, run
`pip install -r requirements.txt` and restart. Each uploaded video is sent once to Meta's cloud
service. The team's script runs unchanged from `backend/model_slot/sam3/sam3_api.py` (a test checks
its hash; to update it, copy the new version over it and update the hash in
`backend/tests/test_sam3.py`). Each run keeps SAM's answer in `data/inspections/<id>/sam3/`;
`python scripts/replay_sam3.py <inspection-id>` replays it offline into a new inspection, without
API calls.

## Crack rating engine

Every crack is rated by the team's `pipe_analysis` engine, vendored in [pipe-analysis/](pipe-analysis/)
and called by [backend/app/pipeline/analysis.py](backend/app/pipeline/analysis.py), the only module
that imports it.

- **Output:** a status per crack (OK / keep an eye on it / plan a repair / urgent repair / needs
  expert review) with a reason, the pipe verdict, and the stretches the camera could not verify.
- **Thresholds:** only in [pipe-analysis/config/thresholds.toml](pipe-analysis/config/thresholds.toml).
- **Re-running one inspection:** its inputs and output are kept in `data/inspections/<id>/analysis/`
  (`defects.json` records the settings used). From `pipe-analysis/`, run
  `python -m pipe_analysis analyze --coco coco.json --images images --run run.json`.

## Assistant

The chat runs on Claude through the backend ([backend/app/chat.py](backend/app/chat.py)); the API key
never reaches the browser.

- **Grounded:** each question is sent with the selected crack's data and photo, or the whole-pipe
  summary.
- **On topic only:** a quick check runs before every answer. Questions that are not about the pipe
  inspection (for example "write Python code") get a short decline and never reach the assistant.
  The assistant's own instructions repeat the same rule.
- **Readable:** replies show real bold text, lists and headings.
- **Offline:** without a key or internet, the chat answers with a summary built from the crack data.

## Tests

```bash
cd backend && .venv\Scripts\python -m pytest                    # pipeline, engine adapter, contract, chat, API
cd pipe-analysis && ..\backend\.venv\Scripts\python -m pytest   # the rating engine's own suite
cd frontend && npm test                                         # timeline labels, formatting, playback, routes
cd frontend && npm run build                                    # type-check + production build
```

Backend tests always use the stand-in detector and empty API keys, so they never call a paid service.

## Project layout

| Path | What |
|---|---|
| `backend/app/pipeline/` | frames → detector → highlighted video → rating (`analysis.py`) → position on the pipe (`assemble.py`) |
| `backend/app/chat.py` | assistant: crack context, topic check, fallback replies |
| `backend/app/config.py` | app settings (sampling, sections, uploads, models) |
| `backend/model_slot/` | the pluggable crack detector; SAM 3.1 wrapper in `sam3/` |
| `backend/scripts/` | demo build, SAM 3.1 replay, model benchmark |
| `pipe-analysis/` | the crack rating engine and its thresholds |
| `frontend/src/pages/` | start, results, crack detector and help screens |
| `frontend/src/components/` | videos, timeline, crack details, chat |
| `frontend/src/playback/PlaybackClock.ts` | keeps the two videos in sync |
| `samples/` | demo footage |
|  |  |

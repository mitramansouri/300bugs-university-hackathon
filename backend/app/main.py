"""PipeScout backend. Start from backend/:  uvicorn app.main:app --reload --port 8010"""
from __future__ import annotations

import logging
import mimetypes
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from . import config, jobs, model_loader, storage
from .api import chat as chat_api
from .api import inspections as inspections_api
from .api import model as model_api

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    jobs.recover_interrupted()
    model_loader.status()  # load the detector once at start-up so the GUI can show its state
    yield


app = FastAPI(title="PipeScout", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Ms-Per-Frame", "X-Score"],
)
app.include_router(inspections_api.router)
app.include_router(model_api.router)
app.include_router(chat_api.router)

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)$")
CHUNK = 1024 * 1024


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/files/{insp_id}/{rel_path:path}")
def serve_file(insp_id: str, rel_path: str, request: Request):
    """Media files with HTTP Range support so browsers can seek (research R2)."""
    try:
        path = storage.safe_file(insp_id, rel_path)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "File not found.") from None
    size = path.stat().st_size
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}

    start, end, status = 0, size - 1, 200
    rng = request.headers.get("range")
    if rng:
        m = RANGE_RE.match(rng.strip())
        if not m or (not m.group(1) and not m.group(2)):
            raise HTTPException(416, "Invalid range.", headers={"Content-Range": f"bytes */{size}"})
        if m.group(1):
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else size - 1
        else:  # suffix range: last N bytes
            start = max(0, size - int(m.group(2)))
        end = min(end, size - 1)
        if start > end or start >= size:
            raise HTTPException(416, "Range not satisfiable.", headers={"Content-Range": f"bytes */{size}"})
        status = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(end - start + 1)

    def body():
        with path.open("rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(CHUNK, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(body(), status_code=status, media_type=ctype, headers=headers)

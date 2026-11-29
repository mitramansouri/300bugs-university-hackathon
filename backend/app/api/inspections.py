"""Inspection endpoints (contracts/rest-api.md)."""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import config, jobs, storage
from ..pipeline import process
from ..pipeline.route import RouteError, parse_route_csv
from ..pipeline.run_model import read_scores

router = APIRouter(prefix="/api/inspections", tags=["inspections"])


# --- read (US1) ---------------------------------------------------------------------------

@router.get("")
def list_inspections() -> list[dict]:
    return storage.list_inspections()


@router.get("/{insp_id}/status")
def get_status(insp_id: str) -> dict:
    try:
        return storage.read_status(insp_id)
    except KeyError:
        raise HTTPException(404, "Unknown inspection.") from None


@router.get("/{insp_id}")
def get_inspection(insp_id: str) -> dict:
    try:
        status = storage.read_status(insp_id)
    except KeyError:
        raise HTTPException(404, "Unknown inspection.") from None
    if status["state"] != "done":
        raise HTTPException(409, f"The inspection is not ready yet ({status['state']}).")
    return storage.read_inspection(insp_id)


# --- create (US2) -------------------------------------------------------------------------

def _check_speed(speed: float) -> float:
    if not (speed > 0) or speed > 10:
        raise HTTPException(400, "speedMps must be above 0 and at most 10 (for example 0.1).")
    return float(speed)


def _video_ext(upload: UploadFile, label: str) -> str:
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in config.ALLOWED_VIDEO_EXT:
        raise HTTPException(400, f"The {label} must be an MP4, MOV, AVI or MKV file.")
    return ext


def _save(upload: UploadFile, dst: Path) -> None:
    written = 0
    with dst.open("wb") as f:
        while chunk := upload.file.read(1024 * 1024):
            written += len(chunk)
            if written > config.MAX_UPLOAD_BYTES:
                raise HTTPException(400, "The file is larger than 2 GB.")
            f.write(chunk)
    if written == 0:
        raise HTTPException(400, f"The file {upload.filename!r} is empty.")


def _read_route(upload: UploadFile) -> str:
    text = upload.file.read().decode("utf-8-sig", errors="replace")
    try:
        parse_route_csv(text)
    except RouteError as exc:
        raise HTTPException(400, str(exc)) from None
    return text


def _new_inspection_or_cleanup(save_fn) -> str:
    insp_id, folder = storage.create_inspection()
    try:
        save_fn(folder / "input")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return insp_id


@router.post("", status_code=201)
def create_inspection(
    video: UploadFile = File(...),
    route: UploadFile | None = File(default=None),
    speedMps: float | None = Form(default=None),
) -> dict:
    speed = _check_speed(speedMps if speedMps is not None else config.DEFAULT_SPEED_MPS)
    ext = _video_ext(video, "video")
    route_text = _read_route(route) if route is not None else None

    def save(inp: Path) -> None:
        if route_text is not None:
            (inp / "route.csv").write_text(route_text, encoding="utf-8")
        _save(video, inp / f"video{ext}")

    insp_id = _new_inspection_or_cleanup(save)
    jobs.submit(insp_id, process.process_upload, speed, None, route_text is None, speedMps is None)
    return {"id": insp_id}


@router.post("/import", status_code=201)
def import_inspection(
    originalVideo: UploadFile = File(...),
    processedVideo: UploadFile = File(...),
    scores: UploadFile = File(...),
    route: UploadFile = File(...),
    speedMps: float = Form(...),
) -> dict:
    speed = _check_speed(speedMps)
    ext_o = _video_ext(originalVideo, "original video")
    ext_p = _video_ext(processedVideo, "processed video")
    route_text = _read_route(route)
    scores_text = scores.file.read().decode("utf-8-sig", errors="replace")

    def save(inp: Path) -> None:
        (inp / "route.csv").write_text(route_text, encoding="utf-8")
        (inp / "scores.csv").write_text(scores_text, encoding="utf-8")
        try:
            read_scores(inp / "scores.csv")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        _save(originalVideo, inp / f"originalVideo{ext_o}")
        _save(processedVideo, inp / f"processedVideo{ext_p}")

    insp_id = _new_inspection_or_cleanup(save)
    jobs.submit(insp_id, process.process_import, speed)
    return {"id": insp_id}

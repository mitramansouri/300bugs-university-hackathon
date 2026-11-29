"""Detector status and "Test model" (contracts/rest-api.md Model)."""
from __future__ import annotations

import time

import cv2
import numpy as np
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from .. import config, model_loader
from ..pipeline.run_model import check_prediction, downscale, overlay
from ..pipeline.synthetic import sample_frame

router = APIRouter(prefix="/api/model", tags=["model"])


@router.get("")
def get_model() -> dict:
    return model_loader.status()


@router.post("/test")
def test_model(frame: UploadFile | None = File(None)) -> Response:
    try:
        model = model_loader.get_model()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from None

    if frame is not None and frame.filename:
        img = cv2.imdecode(np.frombuffer(frame.file.read(), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(400, "That file is not an image the app can read (try JPG or PNG).")
    else:
        img = sample_frame()

    small = downscale(img, config.MODEL_MAX_SIDE)
    t0 = time.perf_counter()
    try:
        mask, score = model.predict(small)
        mask, score = check_prediction(mask, score, small.shape[:2])
    except Exception as exc:
        if getattr(exc, "plain", False):  # e.g. SAM 3.1: already a plain, secret-free message (feature 010)
            raise HTTPException(500, str(exc)) from None
        raise HTTPException(500, f"The detector failed on this frame: {type(exc).__name__}: {exc}") from None
    ms = (time.perf_counter() - t0) * 1000
    model_loader.record_ms_per_frame(ms)

    out = overlay(small, mask)
    ok, png = cv2.imencode(".png", out)
    if not ok:
        raise HTTPException(500, "Could not encode the result image.")
    return Response(
        png.tobytes(),
        media_type="image/png",
        headers={"X-Ms-Per-Frame": f"{ms:.1f}", "X-Score": f"{score:.3f}"},
    )

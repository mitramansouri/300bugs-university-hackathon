"""Single background worker (research R5; clarification Q3: one inspection at a time)."""
from __future__ import annotations

import logging
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from . import storage
from .pipeline.route import RouteError
from .pipeline.video_io import VideoError

log = logging.getLogger("pipescout.jobs")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipescout-worker")


def submit(insp_id: str, fn: Callable, *args) -> None:
    storage.write_status(insp_id, "queued", 0.0, "queued")

    def run() -> None:
        try:
            fn(insp_id, *args)
        except (RouteError, VideoError, ValueError, FileNotFoundError, RuntimeError) as exc:
            log.warning("Inspection %s failed: %s", insp_id, exc)
            storage.write_status(insp_id, "error", 0.0, "error", str(exc))
        except Exception as exc:  # unexpected: keep the details in the log, plain text for the user
            log.error("Inspection %s crashed:\n%s", insp_id, traceback.format_exc())
            storage.write_status(insp_id, "error", 0.0, "error", f"Processing failed unexpectedly ({type(exc).__name__}: {exc}).")

    _executor.submit(run)


def recover_interrupted() -> None:
    """data-model.md JobStatus transitions: leftovers from a previous run become errors."""
    for item in storage.list_inspections():
        if item["state"] in ("queued", "processing"):
            storage.write_status(item["id"], "error", 0.0, "error", "Processing was interrupted. Please start it again.")

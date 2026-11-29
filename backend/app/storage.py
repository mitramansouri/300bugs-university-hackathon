"""One folder per inspection on disk (constitution Principle VI; data-model.md)."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def inspection_dir(insp_id: str) -> Path:
    if not ID_RE.match(insp_id):
        raise KeyError(insp_id)
    return config.DATA_DIR / insp_id


def new_inspection_id() -> str:
    """data-model.md Inspection.id: insp-YYYYMMDD-HHMMSS (+ -n if taken)."""
    base = "insp-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate, n = base, 1
    while (config.DATA_DIR / candidate).exists():
        n += 1
        candidate = f"{base}-{n}"
    return candidate


def create_inspection(insp_id: str | None = None) -> tuple[str, Path]:
    insp_id = insp_id or new_inspection_id()
    folder = inspection_dir(insp_id)
    (folder / "input").mkdir(parents=True, exist_ok=True)
    (folder / "frames").mkdir(exist_ok=True)
    write_json(folder / "meta.json", {"id": insp_id, "createdAt": now_iso()})
    write_status(insp_id, "queued", 0.0, "queued")
    return insp_id, folder


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# On Windows a file can't be replaced while another thread has it open, so JSON reads and
# writes in this process share one lock; the retries cover other processes (e.g. make_demo).
_io_lock = threading.RLock()
_RETRY_SEC = 2.0


def _retry(fn):
    deadline = time.monotonic() + _RETRY_SEC
    while True:
        try:
            return fn()
        except (PermissionError, json.JSONDecodeError):
            if time.monotonic() > deadline:
                raise
            time.sleep(0.01)


def write_json(path: Path, data: Any) -> None:
    """Atomic write so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        with _io_lock:
            _retry(lambda: os.replace(tmp, path))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_json(path: Path) -> Any:
    with _io_lock:
        return _retry(lambda: json.loads(path.read_text(encoding="utf-8")))


# --- status.json (data-model.md JobStatus) -------------------------------------------------

def write_status(insp_id: str, state: str, progress: float, stage: str, error: str | None = None) -> None:
    write_json(
        inspection_dir(insp_id) / "status.json",
        {"state": state, "progress": round(max(0.0, min(1.0, progress)), 4), "stage": stage, "error": error},
    )


def read_status(insp_id: str) -> dict:
    path = inspection_dir(insp_id) / "status.json"
    if not path.exists():
        raise KeyError(insp_id)
    return read_json(path)


# --- inspection.json ------------------------------------------------------------------------

def write_inspection(insp_id: str, data: dict) -> None:
    write_json(inspection_dir(insp_id) / "inspection.json", data)


def read_inspection(insp_id: str) -> dict:
    path = inspection_dir(insp_id) / "inspection.json"
    if not path.exists():
        raise FileNotFoundError(insp_id)
    return read_json(path)


def read_meta(insp_id: str) -> dict:
    path = inspection_dir(insp_id) / "meta.json"
    return read_json(path) if path.exists() else {"id": insp_id, "createdAt": now_iso()}


def list_inspections() -> list[dict]:
    if not config.DATA_DIR.exists():
        return []
    items = []
    for folder in config.DATA_DIR.iterdir():
        if not folder.is_dir() or not ID_RE.match(folder.name):
            continue
        try:
            status = read_status(folder.name)
        except (KeyError, ValueError):
            continue
        meta = read_meta(folder.name)
        source = None
        if (folder / "inspection.json").exists():
            try:
                source = read_json(folder / "inspection.json")["inspection"].get("source")
            except (ValueError, KeyError):
                pass
        items.append({"id": folder.name, "createdAt": meta["createdAt"], "state": status["state"], "source": source})
    items.sort(key=lambda i: i["createdAt"], reverse=True)
    return items


def safe_file(insp_id: str, rel_path: str) -> Path:
    """Resolve a path inside an inspection folder; refuse anything outside it."""
    root = inspection_dir(insp_id).resolve()
    target = (root / rel_path).resolve()
    if root not in target.parents or not target.is_file():
        raise FileNotFoundError(rel_path)
    return target

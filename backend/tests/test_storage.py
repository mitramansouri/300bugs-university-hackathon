"""Regression: status.json must survive concurrent polling while the worker writes
(on Windows a file open for reading can't be replaced)."""
import threading

from app import config, storage


def test_concurrent_status_reads_and_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    storage.create_inspection("race")
    errors: list[str] = []
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            try:
                storage.read_status("race")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"read {type(exc).__name__}")

    readers = [threading.Thread(target=reader) for _ in range(3)]
    for t in readers:
        t.start()
    try:
        for i in range(500):
            try:
                storage.write_status("race", "processing", i / 500, "detecting cracks")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"write {type(exc).__name__}")
    finally:
        stop.set()
        for t in readers:
            t.join()
    assert errors == []
    assert storage.read_status("race")["progress"] == round(499 / 500, 4)
    assert not list((tmp_path / "race").glob("*.tmp"))

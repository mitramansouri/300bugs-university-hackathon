"""Start-up recovery (spec FR-013): leftover queued/processing jobs become errors."""
from app import config, jobs, storage


def test_recover_interrupted(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    storage.create_inspection("a")
    storage.write_status("a", "processing", 0.4, "detecting cracks")
    storage.create_inspection("b")  # queued
    storage.create_inspection("c")
    storage.write_status("c", "done", 1.0, "done")

    jobs.recover_interrupted()

    for insp in ("a", "b"):
        s = storage.read_status(insp)
        assert s["state"] == "error" and "interrupted" in s["error"]
    assert storage.read_status("c")["state"] == "done"

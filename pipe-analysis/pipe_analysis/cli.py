"""Command line: analyze / fake / demo (contracts/cli.md)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pipe_analysis import config, fake, io_output, pipeline, render
from pipe_analysis.io_input import InputError, PreviousMismatch
from pipe_analysis.models import Mode


def _safe(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in s)


def run_analyze(coco, images, run=None, previous=None, config_path=None, out=None):
    cfg = config.load_config(config_path)
    result = pipeline.analyze(coco, images, run, previous, cfg)
    out = Path(out) if out else Path("out") / f"{_safe(result.pipe_id)}_{_safe(result.run_label)}"
    out.mkdir(parents=True, exist_ok=True)
    artifacts = {"summary_txt": "summary.txt", "unrolled_png": None, "annotated_dir": "annotated"}
    render.render_annotated(result, out / "annotated")
    render.write_summary_txt(result, out / "summary.txt")
    if result.mode == Mode.RUN:
        render.render_unrolled(result, out / "unrolled.png")
        artifacts["unrolled_png"] = "unrolled.png"
    io_output.write_json(io_output.build(result, artifacts), out / "defects.json")
    return result, out


def _print_result(result, out: Path) -> None:
    s = result.summary
    print(f"{s.pipe_id} [{result.run_label}]: {s.status.value.upper()}")
    print(f"  {s.reason}")
    print(f"  outputs: {out}/")


def cmd_analyze(a) -> int:
    result, out = run_analyze(a.coco, a.images, a.run, a.previous, a.config, a.out)
    _print_result(result, out)
    return 0


def cmd_fake(a) -> int:
    out = fake.generate(a.out, a.seed)
    print(f"fake data written to {out}/")
    return 0


def cmd_demo(a) -> int:
    data = fake.generate("data/fake", 42)
    base = Path(a.out)
    res_a, out_a = run_analyze(data / "run_A/coco.json", data / "run_A/images", data / "run_A/run.json",
                               out=base / "run_A")
    res_b, out_b = run_analyze(data / "run_B/coco.json", data / "run_B/images", data / "run_B/run.json",
                               previous=out_a / "defects.json", out=base / "run_B")
    for res, out in ((res_a, out_a), (res_b, out_b)):
        _print_result(res, out)
        print(f"  map: {out / 'unrolled.png'}   summary: {out / 'summary.txt'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pipe_analysis", description="Crack masks -> inspection decision")
    sub = p.add_subparsers(dest="command", required=True)
    an = sub.add_parser("analyze", help="analyse one COCO export (+ optional run.json)")
    an.add_argument("--coco", required=True)
    an.add_argument("--images", required=True)
    an.add_argument("--run")
    an.add_argument("--previous")
    an.add_argument("--config")
    an.add_argument("--out")
    an.set_defaults(func=cmd_analyze)
    fk = sub.add_parser("fake", help="write synthetic runs to data/fake")
    fk.add_argument("--out", default="data/fake")
    fk.add_argument("--seed", type=int, default=42)
    fk.set_defaults(func=cmd_fake)
    dm = sub.add_parser("demo", help="fake data -> analyse run A -> analyse run B vs A")
    dm.add_argument("--out", default="out/demo")
    dm.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except InputError as e:
        for line in e.problems:
            print(line, file=sys.stderr)
        return 2
    except config.ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    except PreviousMismatch as e:
        print(e, file=sys.stderr)
        return 3

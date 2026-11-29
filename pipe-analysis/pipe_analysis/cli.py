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


def make_ai(cfg: dict, fake: bool = False, client=None):
    """(client, unavailable_reason). Missing credentials are not an error: opinions say 'unavailable'."""
    from pipe_analysis.ai.client import AIUnavailable, make_client

    if client is not None:
        return client, None
    try:
        return make_client(cfg, fake), None
    except AIUnavailable as e:
        return None, e.reason


def run_analyze(coco, images, run=None, previous=None, config_path=None, out=None, coarse_masks=False,
                ai=False, ai_cache_dir=None, ai_fake=False, ai_client=None, ai_requested=()):
    cfg = config.load_config(config_path)
    if coarse_masks:  # hand-drawn polygons: width and skeleton branching are not measurable
        cfg["rules"]["use_width_rules"] = False
        cfg["rules"]["use_branching_rules"] = False
    result = pipeline.analyze(coco, images, run, previous, cfg)
    out = Path(out) if out else Path("out") / f"{_safe(result.pipe_id)}_{_safe(result.run_label)}"
    out.mkdir(parents=True, exist_ok=True)
    artifacts = {"summary_txt": "summary.txt", "unrolled_png": None, "annotated_dir": "annotated"}
    render.render_annotated(result, out / "annotated")
    if ai:
        client, why = make_ai(cfg, ai_fake, ai_client)
        pipeline.run_ai(result, out, client, cfg, Path(ai_cache_dir) if ai_cache_dir else out / "ai" / "cache",
                        requested_ids=ai_requested, unavailable_reason=why)
    else:
        pipeline.mark_ai_not_requested(result, cfg)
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
    result, out = run_analyze(a.coco, a.images, a.run, a.previous, a.config, a.out, a.coarse_masks,
                              a.ai or a.ai_fake, a.ai_cache_dir, a.ai_fake)
    _print_result(result, out)
    return 0


def cmd_fake(a) -> int:
    out = fake.generate(a.out, a.seed)
    print(f"fake data written to {out}/")
    return 0


def run_demo(out="out/demo", ai=False, ai_cache_dir=None, ai_fake=False, requested_b=()):
    """Fake data -> run A -> run B vs A. Returns (result A, out A, result B, out B)."""
    data = fake.generate("data/fake", 42)
    base = Path(out)
    kw = dict(ai=ai or ai_fake, ai_cache_dir=ai_cache_dir, ai_fake=ai_fake)
    res_a, out_a = run_analyze(data / "run_A/coco.json", data / "run_A/images", data / "run_A/run.json",
                               out=base / "run_A", **kw)
    res_b, out_b = run_analyze(data / "run_B/coco.json", data / "run_B/images", data / "run_B/run.json",
                               previous=out_a / "defects.json", out=base / "run_B", ai_requested=requested_b, **kw)
    return res_a, out_a, res_b, out_b


def cmd_demo(a) -> int:
    res_a, out_a, res_b, out_b = run_demo(a.out, a.ai, a.ai_cache_dir, a.ai_fake)
    print(f"Run A ({res_a.run_label}): {res_a.summary.status.value.upper()}  -> {out_a}/")
    print()
    print(story(res_b, out_b))
    return 0


# Test scenarios for the shared UI (UI_TESTING.md): defects whose AI opinion is prepared in advance.
UI_SCENARIO_DEFECTS = ("D-002", "D-003")


def cmd_ui_demo(a) -> int:
    """One command for the UI teammate: demo data + AI opinions for the test scenarios + serve run B."""
    print("Preparing demo runs A/B with AI second opinions (first time ~30 s, then cached)...")
    _, _, res_b, out_b = run_demo(a.out, True, a.ai_cache_dir, a.ai_fake, UI_SCENARIO_DEFECTS)
    print()
    print(story(res_b, out_b))
    base = f"http://{a.host}:{a.port}"
    print("\nTest scenarios (UI_TESTING.md):")
    for did in UI_SCENARIO_DEFECTS:
        d = next(x for x in res_b.defects if x.defect_id == did)
        op = d.ai_opinion or {}
        ai = render.ai_cell(op) if op.get("status") == "done" else f"{op.get('status')}: {op.get('status_note')}"
        print(f"  {did} {d.status.value.upper():12} photo {base}/api/frames/{d.best_frame}?kind=annotated  AI: {ai}")
    if a.no_serve:
        return 0
    print()
    from pipe_analysis import server
    cfg = config.load_config()
    client, why = make_ai(cfg, a.ai_fake)
    server.serve(out_b, cfg, a.host, a.port, client, why, a.ai_cache_dir)
    return 0


def cmd_serve(a) -> int:
    from pipe_analysis import server

    if not (Path(a.out) / "defects.json").is_file():
        print(f"{a.out}/defects.json not found: run `analyze` or `demo` first", file=sys.stderr)
        return 2
    cfg = config.load_config(a.config)
    client, why = make_ai(cfg, a.ai_fake)
    server.serve(a.out, cfg, a.host, a.port, client, why, a.ai_cache_dir, a.config)
    return 0


def story(result, out: Path) -> str:
    """Short human-readable account of one analysed run (for the demo / pitch)."""
    s = result.summary
    since = f" ({result.previous.get('run_label')} → {result.run_label})" if result.previous else ""
    lines = [f"=== Pipe {s.pipe_id}{since} ===", f"Status: {s.status.value.upper()}"]
    worst = next((d for d in result.defects if d.status == s.status), None)
    if worst is not None:
        g = worst.geometry
        where = f"{worst.distance_m:.1f} m" if worst.distance_m is not None else worst.best_frame
        clock = f", {g.clock:g} o'clock" if g.clock is not None else ""
        lines.append(f"Worst crack: {worst.defect_id} at {where}{clock}")
        lines.append(f"  why: {worst.reason}")
    if s.change_counts:
        lines.append("What changed: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in s.change_counts.items() if v))
    if s.ai_summary:
        from pipe_analysis.summary import ai_line
        lines.append(ai_line(s.ai_summary))
        for d in result.defects:
            op = d.ai_opinion or {}
            if op.get("status") == "done":
                lines.append(f"  {d.defect_id} ({d.status.value}): AI {render.ai_cell(op)} — "
                             f"{op['disagreement_reason'] or op['findings'][0]}")
    if s.unverified_stretches:
        lines.append("Not verified: " + "; ".join(f"{u.from_m:.1f}–{u.to_m:.1f} m ({u.cause.replace('_', ' ')})"
                                                  for u in s.unverified_stretches))
    lines.append(f"Pipe map:   {out / 'unrolled.png'}")
    lines.append(f"Frames:     {out / 'annotated'}/")
    lines.append(f"Details:    {out / 'summary.txt'}, {out / 'defects.json'}")
    return "\n".join(lines)


def _ai_flags(p) -> None:
    p.add_argument("--ai", action="store_true", help="add AI second opinions (advisory; statuses come from the rules)")
    p.add_argument("--ai-cache-dir", help="where AI answers are cached (default: <out>/ai/cache)")
    p.add_argument("--ai-fake", action="store_true", help="use canned fake AI answers (no network; implies --ai)")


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
    an.add_argument("--coarse-masks", action="store_true",
                    help="masks are coarse hand-drawn polygons: switch off width and branching rules")
    _ai_flags(an)
    an.set_defaults(func=cmd_analyze)
    fk = sub.add_parser("fake", help="write synthetic runs to data/fake")
    fk.add_argument("--out", default="data/fake")
    fk.add_argument("--seed", type=int, default=42)
    fk.set_defaults(func=cmd_fake)
    dm = sub.add_parser("demo", help="fake data -> analyse run A -> analyse run B vs A")
    dm.add_argument("--out", default="out/demo")
    _ai_flags(dm)
    dm.set_defaults(func=cmd_demo)
    ud = sub.add_parser("ui-demo", help="demo data + AI opinions for the UI test scenarios, then serve run B")
    ud.add_argument("--out", default="out/demo")
    ud.add_argument("--host", default="127.0.0.1")
    ud.add_argument("--port", type=int, default=8765)
    ud.add_argument("--ai-cache-dir", help="where AI answers are cached (default: <out>/<run>/ai/cache)")
    ud.add_argument("--ai-fake", action="store_true", help="canned fake AI answers (no network, no key)")
    ud.add_argument("--no-serve", action="store_true", help="only prepare the data, do not start the server")
    ud.set_defaults(func=cmd_ui_demo)
    sv = sub.add_parser("serve", help="local HTTP API + AI chat for the shared UI (contracts/api.md)")
    sv.add_argument("--out", required=True, help="analysed run folder (holds defects.json)")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--config")
    sv.add_argument("--ai-cache-dir", help="where AI answers are cached (default: <out>/ai/cache)")
    sv.add_argument("--ai-fake", action="store_true", help="canned fake AI answers (no network)")
    sv.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles/pipes default to cp1252; reasons contain ≥, →
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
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

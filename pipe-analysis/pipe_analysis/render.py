"""Human-facing outputs: summary.txt, unrolled.png (pipe map) and annotated best frames."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import cv2
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

from pipe_analysis import masks  # noqa: E402
from pipe_analysis.models import ALL_STATUSES  # noqa: E402
from pipe_analysis.summary import ai_line  # noqa: E402

STATUS_COLORS = {
    "ok": "#2e9e44", "monitor": "#e6c200", "plan_repair": "#f28c28",
    "urgent": "#d62728", "escalate": "#8e44ad",
}
CHANGE_MARK = {"new": "★ new", "grown": "↑ grown", "shrunk": "↓ shrunk"}


def _fmt_clock(c) -> str:
    return "—" if c is None else f"{c:g}h"


# ---------------------------------------------------------------- summary.txt


def ai_cell(op: dict | None) -> str:
    """Short AI column text: 'agree', 'disagree -> monitor', 'cannot tell', 'unavailable', '—'."""
    if not op or op.get("status") in (None, "not_requested"):
        return "—"
    if op["status"] != "done":
        return op["status"].replace("_", " ")
    if op["verdict"] == "disagree":
        return f"disagree → {op.get('suggested_status') or 'other'}"
    return op["verdict"].replace("_", " ")


def write_summary_txt(result, path: str | Path) -> None:
    s = result.summary
    lines = [
        f"Pipe {s.pipe_id}  ({result.mode.value}, run {result.run_label})",
        f"STATUS: {s.status.value.upper()}",
        f"Reason: {s.reason}",
        f"Frames: {s.frames_usable}/{s.frames_total} usable",
        "Defects: " + ", ".join(f"{k} {v}" for k, v in s.defect_counts.items()),
    ]
    if s.unverified_length_m is not None:
        lines.append(f"Verified: {s.verified_length_m:.1f} m, unverified: {s.unverified_length_m:.1f} m "
                     f"({s.unverified_share:.0%})")
        lines += [f"  unverified {u.from_m:.2f}–{u.to_m:.2f} m: {u.cause} ({u.frame_count} frames)"
                  for u in s.unverified_stretches]
    if s.change_counts:
        lines.append("Changes: " + ", ".join(f"{k} {v}" for k, v in s.change_counts.items() if v))
    if s.ai_summary:
        lines.append(ai_line(s.ai_summary))
    lines += ["", f"{'id':6} {'metres':>7} {'clock':>6} {'span':>6} {'width':>6}  {'status':11} {'change':10} "
              f"{'AI':22} reason"]
    for d in result.defects:
        g = d.geometry
        m = "—" if d.distance_m is None else f"{d.distance_m:.2f}"
        span = "—" if g.span_deg is None else f"{g.span_deg:.0f}°"
        ch = (d.change.label or "—") if d.change else "—"
        lines.append(f"{d.defect_id:6} {m:>7} {_fmt_clock(g.clock):>6} {span:>6} {g.width_rel:>6.3f}  "
                     f"{d.status.value:11} {ch:10} {ai_cell(d.ai_opinion):22} {d.reason}")
    for p in result.previous_only:
        lines.append(f"{p['previous_defect_id']:6} {p['distance_m']:>7.2f} {_fmt_clock(p['clock']):>6}"
                     f" {'':>6} {'':>6}  {'(previous)':11} {p['label']:10} {'':22} {p['text']}")
    if result.warnings:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in result.warnings]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- unrolled.png


def _clock_y(c: float) -> float:
    return 0.0 if c == 12 else c


def _arc_segments(clock_from: float, clock_to: float) -> list[tuple[float, float]]:
    y0, y1 = _clock_y(clock_from), _clock_y(clock_to)
    if y1 == y0:
        return [(y0 - 0.15, y0 + 0.15)]
    return [(y0, y1)] if y1 > y0 else [(y0, 12.0), (0.0, y1)]


def render_unrolled(result, path: str | Path) -> None:
    """Pipe cut open along the top: x = metres, y = clock (12 at top, round to 12 at bottom)."""
    s = result.summary
    fig, ax = plt.subplots(figsize=(13, 4.6), dpi=130)
    for u in s.unverified_stretches:
        ax.add_patch(Rectangle((u.from_m, 0), u.to_m - u.from_m, 12, facecolor="#d0d0d0",
                               edgecolor="#808080", hatch="///", alpha=0.6, lw=0.5, zorder=1))
        ax.text((u.from_m + u.to_m) / 2, 11.6, f"unverified\n({u.cause.replace('_', ' ')})",
                ha="center", va="bottom", fontsize=7, color="#555555", zorder=2)
    for d in result.defects:
        if d.distance_m is None:
            continue
        color, g = STATUS_COLORS[d.status.value], d.geometry
        if g.clock_from is None:
            ax.plot([d.distance_m], [0.3], marker="v", color=color, ms=10, zorder=3)
            ax.annotate(f"{d.defect_id} (no clock)", (d.distance_m, 0.3), xytext=(6, 0),
                        textcoords="offset points", fontsize=7, va="center")
            continue
        for a, b in _arc_segments(g.clock_from, g.clock_to):
            ax.plot([d.distance_m, d.distance_m], [a, b], color=color, lw=7, solid_capstyle="butt", zorder=3)
        label = d.defect_id
        if d.change and d.change.label in CHANGE_MARK:
            label += "  " + CHANGE_MARK[d.change.label]
            if d.change.label == "grown":
                label += f" {d.change.growth_pct:.0f}%"
        ax.annotate(label, (d.distance_m, _clock_y(g.clock)), xytext=(7, 0), textcoords="offset points",
                    fontsize=8, va="center", fontweight="bold" if d.change and d.change.label in CHANGE_MARK else None,
                    zorder=4)
    for p in result.previous_only:
        if p.get("clock") is None:
            continue
        ax.plot([p["distance_m"]], [_clock_y(p["clock"])], marker="x", color="#888888", ms=10, mew=2, zorder=3)
        ax.annotate(f"{p['previous_defect_id']} (prev.) {p['label'].replace('_', ' ')}",
                    (p["distance_m"], _clock_y(p["clock"])), xytext=(7, 0), textcoords="offset points",
                    fontsize=7, color="#666666", va="center")
    ext = s.pipe_extent_m or [0, 1]
    ax.set_xlim(ext[0] - 0.3, ext[1] + 1.2)
    ax.set_ylim(12, 0)
    ax.set_yticks([0, 3, 6, 9, 12], ["12 (top)", "3", "6 (bottom)", "9", "12 (top)"])
    ax.set_xlabel("distance along pipe (m)")
    ax.set_ylabel("clock position")
    ax.grid(alpha=0.3)
    handles = [plt.Line2D([], [], color=STATUS_COLORS[st.value], lw=7, label=st.value.replace("_", " "))
               for st in ALL_STATUSES]
    handles.append(Patch(facecolor="#d0d0d0", edgecolor="#808080", hatch="///", label="unverified"))
    if result.previous_only:
        handles.append(plt.Line2D([], [], color="#888888", marker="x", lw=0, mew=2, label="previous only"))
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=8, frameon=False)
    reason = "\n".join(_wrap(s.reason, 150))
    ax.set_title(f"{s.pipe_id}  ·  run {result.run_label}  ·  {s.status.value.upper()}\n{reason}",
                 fontsize=9, loc="left", color=STATUS_COLORS[s.status.value])
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ---------------------------------------------------------------- annotated frames

_ASCII = {"°": " deg", "≥": ">=", "≤": "<=", "→": "->", "—": "-", "–": "-", "…": "..."}


def _ascii(text: str) -> str:
    for k, v in _ASCII.items():
        text = text.replace(k, v)
    return text.encode("ascii", "replace").decode()


def _bgr(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)


def _wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


def _text(img, txt, org, scale, color):
    cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, txt, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def render_annotated(result, out_dir: str | Path) -> None:
    """One PNG per best frame: mask outlines in status colour, pipe-centre cross, labels, reasons."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = {f.frame_id: f for f in result.frames}
    by_frame = defaultdict(list)
    for d in result.defects:
        if d.best_obs is not None:
            by_frame[d.best_frame].append(d)
    for frame_id, defects in by_frame.items():
        f = frames[frame_id]
        img = cv2.imread(f.image_path) if f.image_path else None
        if img is None:
            img = np.full((f.height, f.width, 3), 60, np.uint8)
        h, w = img.shape[:2]
        scale = max(0.4, w / 1400)
        if f.center_xy is not None:
            cv2.drawMarker(img, (int(f.center_xy[0]), int(f.center_xy[1])), (0, 255, 0),
                           cv2.MARKER_CROSS, max(16, w // 30), 2)
        footer = []
        for d in defects:
            color = _bgr(STATUS_COLORS[d.status.value])
            m = masks.decode(d.best_obs.segmentation, f.height, f.width)
            if m.shape != (h, w):
                m = cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST)
            contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(img, contours, -1, color, 2)
            g = d.geometry
            where = f"{g.clock:g}h {g.span_deg:.0f}deg" if g.clock is not None else "no clock"
            x, y, _, _ = d.best_obs.bbox_px
            _text(img, f"{d.defect_id} {d.status.value.upper()} {where}", (x, max(14, y - 6)), scale, color)
            footer += _wrap(_ascii(f"{d.defect_id}: {d.reason}"), int(w / (scale * 19)))
        footer = footer[-6:]
        lh = int(22 * scale / 0.45)
        y0 = h - lh * len(footer) - 6
        if footer:
            overlay = img.copy()
            cv2.rectangle(overlay, (0, y0 - lh), (w, h), (0, 0, 0), -1)
            img = cv2.addWeighted(overlay, 0.55, img, 0.45, 0)
        for i, line in enumerate(footer):
            _text(img, line, (8, y0 + i * lh), scale, (255, 255, 255))
        name = Path(frame_id).stem + ".png"
        cv2.imwrite(str(out_dir / name), img)
        for d in defects:
            d.annotated_image = f"{out_dir.name}/{name}"

"""Human-facing outputs: summary.txt and unrolled.png (basic version, Round 1)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from pipe_analysis.models import ALL_STATUSES  # noqa: E402

STATUS_COLORS = {
    "ok": "#2e9e44", "monitor": "#e6c200", "plan_repair": "#f28c28",
    "urgent": "#d62728", "escalate": "#8e44ad",
}


def _fmt_clock(c) -> str:
    return "—" if c is None else (f"{c:g}h")


def write_summary_txt(result, path: str | Path) -> None:
    s = result.summary
    lines = [
        f"Pipe {s.pipe_id}  ({result.mode.value}, run {result.run_label})",
        f"STATUS: {s.status.value.upper()}",
        f"Reason: {s.reason}",
        f"Frames: {s.frames_usable}/{s.frames_total} usable",
        "Defects: " + ", ".join(f"{k} {v}" for k, v in s.defect_counts.items()),
        "",
        f"{'id':6} {'metres':>7} {'clock':>6} {'span':>6} {'width':>6}  {'status':11} reason",
    ]
    for d in result.defects:
        g = d.geometry
        m = "—" if d.distance_m is None else f"{d.distance_m:.2f}"
        span = "—" if g.span_deg is None else f"{g.span_deg:.0f}°"
        lines.append(f"{d.defect_id:6} {m:>7} {_fmt_clock(g.clock):>6} {span:>6} {g.width_rel:>6.3f}  "
                     f"{d.status.value:11} {d.reason}")
    if result.warnings:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in result.warnings]
    Path(path).write_text("\n".join(lines) + "\n")


def _clock_y(c: float) -> float:
    return 0.0 if c == 12 else c


def render_unrolled(result, path: str | Path) -> None:
    """x = metres along the pipe, y = clock (12 at top, round to 12 at bottom)."""
    s = result.summary
    fig, ax = plt.subplots(figsize=(12, 4.2), dpi=120)
    for d in result.defects:
        color = STATUS_COLORS[d.status.value]
        g = d.geometry
        if d.distance_m is None:
            continue
        if g.clock_from is None:
            ax.plot([d.distance_m], [12.4], marker="v", color=color, ms=9, clip_on=False)
            continue
        y0, y1 = _clock_y(g.clock_from), _clock_y(g.clock_to)
        segs = [(y0, y1)] if y1 >= y0 else [(y0, 12.0), (0.0, y1)]
        for a, b in segs:
            ax.plot([d.distance_m, d.distance_m], [a, b], color=color, lw=6, solid_capstyle="butt")
        ax.annotate(d.defect_id, (d.distance_m, _clock_y(g.clock)), xytext=(5, 0),
                    textcoords="offset points", fontsize=7, va="center")
    ext = s.pipe_extent_m or [0, 1]
    ax.set_xlim(ext[0] - 0.2, ext[1] + 0.5)
    ax.set_ylim(12, 0)
    ax.set_yticks(range(0, 13, 3), ["12", "3", "6", "9", "12"])
    ax.set_xlabel("distance along pipe (m)")
    ax.set_ylabel("clock position")
    ax.grid(alpha=0.3)
    handles = [plt.Line2D([], [], color=STATUS_COLORS[st.value], lw=6, label=st.value) for st in ALL_STATUSES]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=8, frameon=False)
    reason = s.reason if len(s.reason) <= 110 else s.reason[:107] + "…"
    ax.set_title(f"{s.pipe_id} — {s.status.value.upper()}\n{reason}", fontsize=9, loc="left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)

import { useEffect, useMemo, useRef, useState } from "react";
import type { PlaybackClock } from "../playback/PlaybackClock";
import { useView } from "../store";
import type { Crack } from "../types";
import { firstSeenLabels } from "../lib/firstSeen";
import { STATUS_LABEL, STATUS_TONE, clock as fmtClock, crackSentence } from "../lib/format";

interface Props {
  clock: PlaybackClock;
  duration: number;
  cracks: Crack[];
  onPickCrack: (c: Crack) => void;
  /** Called with the earliest crack of a first-seen label; the caller seeks to its startSec (011 FR-007). */
  onPickFirstSeen: (c: Crack) => void;
}

/** Shared controls + timeline with one status-coloured tick per crack (spec FR-017, FR-019, FR-020; 009 FR-009a)
 * and, under the bar, one first-seen time label per crack or shared group (011 FR-001–FR-008).
 * Unverified stretches are listed under the video only, not drawn on the bar (user choice 2026-11-29). */
export function Timeline({ clock, duration, cracks, onPickCrack, onPickFirstSeen }: Props) {
  const currentTime = useView((s) => s.currentTime);
  const playing = useView((s) => s.playing);
  const selected = useView((s) => s.selectedCrackId);
  const bar = useRef<HTMLDivElement>(null);
  const [barWidth, setBarWidth] = useState(0);

  // Labels are re-laid out when the bar changes size, never on clock ticks (011 research R5).
  useEffect(() => {
    const el = bar.current;
    if (!el) return;
    setBarWidth(el.getBoundingClientRect().width);
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => setBarWidth(entries[0].contentRect.width));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const labels = useMemo(() => firstSeenLabels(cracks, duration, barWidth), [cracks, duration, barWidth]);
  const pct = (t: number) => `${Math.min(100, Math.max(0, (t / Math.max(duration, 0.001)) * 100))}%`;

  const seekFromPointer = (clientX: number) => {
    const rect = bar.current?.getBoundingClientRect();
    if (!rect) return;
    const frac = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    void clock.seek(frac * duration);
  };

  return (
    <div className={`timeline${labels.length > 0 ? " has-first-seen" : ""}`}>
      <button className="btn btn-play" onClick={() => clock.toggle()} aria-label={playing ? "Pause" : "Play"}>
        {playing ? "❚❚ Pause" : "▶ Play"}
      </button>
      <div className="timeline-track">
        <div
          className="timeline-bar"
          ref={bar}
          role="slider"
          aria-label="Video position"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(currentTime)}
          tabIndex={0}
          onPointerDown={(e) => {
            if ((e.target as HTMLElement).closest(".tick")) return;
            (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
            seekFromPointer(e.clientX);
          }}
          onPointerMove={(e) => {
            if (e.buttons === 1 && !(e.target as HTMLElement).closest(".tick")) seekFromPointer(e.clientX);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") void clock.seek(currentTime + 5);
            if (e.key === "ArrowLeft") void clock.seek(currentTime - 5);
            if (e.key === " ") {
              e.preventDefault();
              clock.toggle();
            }
          }}
        >
          <div className="timeline-fill" style={{ width: pct(currentTime) }} />
          {cracks.map((c) => (
            <button
              key={c.id}
              className={`tick tone-${STATUS_TONE[c.status]}${c.needsReview ? " tick-review" : ""}${c.id === selected ? " tick-selected" : ""}`}
              style={{ left: pct(c.timeSec) }}
              title={`${c.id}: ${crackSentence(c)}`}
              aria-label={`${c.id} at ${fmtClock(c.timeSec)}, ${STATUS_LABEL[c.status]}${c.needsReview && c.status !== "escalate" ? ", needs expert review" : ""}`}
              onClick={() => onPickCrack(c)}
            />
          ))}
          <div className="timeline-cursor" style={{ left: pct(currentTime) }} />
        </div>
        {labels.length > 0 && (
          <div className="first-seen" role="group" aria-label="When each crack is first seen">
            {labels.map((l) => (
              <button
                key={l.key}
                type="button"
                className={`first-seen-label${l.cracks.some((c) => c.id === selected) ? " is-selected" : ""}`}
                style={{ left: l.leftPx }}
                title={l.spoken}
                aria-label={l.spoken}
                onClick={() => onPickFirstSeen(l.cracks[0])}
              >
                <span className="first-seen-stem" style={{ left: l.stemPx - l.leftPx }} aria-hidden="true" />
                {l.text}
              </button>
            ))}
          </div>
        )}
      </div>
      <span className="timeline-time">
        {fmtClock(currentTime)} / {fmtClock(duration)}
      </span>
    </div>
  );
}

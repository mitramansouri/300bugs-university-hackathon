// First-seen time labels under the results timeline (feature 011).
// Times come only from each crack's own startSec (constitution Principle V); every crack is in
// exactly one label, and no two labels show the same time (spec FR-002, FR-005, FR-006).
import type { Crack } from "../types";
import { clock } from "./format";

export interface FirstSeenLabel {
  /** Id of the first crack in the label (stable React key). */
  key: string;
  /** Earliest first-seen time among the label's cracks, in seconds. */
  timeSec: number;
  /** Just the time, "0:02", also when several cracks share the label (the count is in `spoken`). */
  text: string;
  /** Hover text and screen-reader name: every crack with its own first-seen time. */
  spoken: string;
  /** Sorted by (startSec, id); cracks[0] is the crack a selection picks (FR-007). */
  cracks: Crack[];
  /** x of timeSec on the bar, in px. */
  stemPx: number;
  /** Left edge of the label, in px, kept inside [0, width − widthPx]. */
  leftPx: number;
  widthPx: number;
}

/** Space kept between two labels, in px. */
export const LABEL_GAP_PX = 6;

/** Generous width estimate for the 0.75 rem tabular label font plus padding (research R4). */
export function estimateLabelWidth(text: string): number {
  return Math.ceil(text.length * 7.2 + 16);
}

const byStartThenId = (a: Crack, b: Crack) =>
  a.startSec - b.startSec || a.id.localeCompare(b.id, undefined, { numeric: true });

/** Lays out one label per group of cracks; see data-model.md FirstSeenLabel for the invariants. */
export function firstSeenLabels(
  cracks: Crack[],
  durationSec: number,
  widthPx: number,
  measure: (text: string) => number = estimateLabelWidth,
): FirstSeenLabel[] {
  if (!(widthPx > 0) || cracks.length === 0) return [];

  const seen = new Set<string>();
  const unique: Crack[] = [];
  for (const c of cracks) {
    if (seen.has(c.id)) continue; // the same crack listed twice still gets one label (FR-002)
    seen.add(c.id);
    unique.push(c);
  }
  unique.sort(byStartThenId);

  // Cracks first seen in the same whole second always share a label (FR-005).
  const seconds: Crack[][] = [];
  for (const c of unique) {
    const last = seconds[seconds.length - 1];
    if (last && Math.floor(last[0].startSec) === Math.floor(c.startSec)) last.push(c);
    else seconds.push([c]);
  }

  return layout(seconds, durationSec, widthPx, measure);
}

function layout(
  seconds: Crack[][],
  durationSec: number,
  widthPx: number,
  measure: (text: string) => number,
): FirstSeenLabel[] {
  const duration = Math.max(durationSec, 0.001);
  const xOf = (t: number) => Math.min(widthPx, Math.max(0, (t / duration) * widthPx));

  const build = (group: Crack[]): FirstSeenLabel => {
    const timeSec = group[0].startSec;
    const text = clock(timeSec);
    const spoken =
      group.length > 1
        ? `First seen: ${group.map((c) => `crack ${c.id} at ${clock(c.startSec)}`).join(", ")}`
        : `Crack ${group[0].id} first seen at ${clock(timeSec)}`;
    const w = measure(text);
    const stemPx = xOf(timeSec);
    return {
      key: group[0].id,
      timeSec,
      text,
      spoken,
      cracks: group,
      stemPx,
      leftPx: Math.max(0, Math.min(stemPx, widthPx - w)),
      widthPx: w,
    };
  };

  const overlaps = (a: FirstSeenLabel, b: FirstSeenLabel) => a.leftPx + a.widthPx + LABEL_GAP_PX > b.leftPx;

  const labels: FirstSeenLabel[] = [];
  for (const group of seconds) {
    labels.push(build(group));
    // A label pushed left by the right edge, or one that grew by merging, may touch its neighbour.
    while (labels.length > 1 && overlaps(labels[labels.length - 2], labels[labels.length - 1])) {
      const b = labels.pop()!;
      const a = labels.pop()!;
      labels.push(build([...a.cracks, ...b.cracks]));
    }
  }
  return labels;
}

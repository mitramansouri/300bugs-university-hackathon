// Plain words first (constitution Principle I), uncertainty visible (Principle II).
import type { Crack, InspectionData, Orientation, RatingStatus } from "../types";

/** data-model.md RatingStatus plain words (spec FR-005a). */
export const STATUS_LABEL: Record<RatingStatus, string> = {
  ok: "OK, no action",
  monitor: "Keep an eye on it",
  plan_repair: "Plan a repair",
  urgent: "Urgent repair",
  escalate: "Needs expert review",
};

export const STATUS_EXPLAIN: Record<RatingStatus, string> = {
  ok: "A small crack within the team's limits. No repair is suggested.",
  monitor: "Worth checking again at the next inspection to see whether it grows.",
  plan_repair: "Big enough that a repair should be planned.",
  urgent: "Serious enough that a repair should not wait.",
  escalate: "The app could not rate this one. An expert should look at the video.",
};

/** data-model.md RatingStatus colour → CSS tone (status-green … status-review). */
export const STATUS_TONE: Record<RatingStatus, "green" | "yellow" | "orange" | "red" | "review"> = {
  ok: "green",
  monitor: "yellow",
  plan_repair: "orange",
  urgent: "red",
  escalate: "review",
};

/** Ladder order; escalate sits outside it and sorts first because it needs a person. */
export const STATUS_RANK: Record<RatingStatus, number> = { escalate: 5, urgent: 4, plan_repair: 3, monitor: 2, ok: 1 };

/** Repair-level statuses (the advice notice they used to carry was removed from the UI on 2026-11-29). */
export const REPAIR_STATUSES: RatingStatus[] = ["plan_repair", "urgent"];

const ORIENTATION_WORDS: Record<Orientation, string> = {
  circumferential: "around the pipe",
  longitudinal: "along the pipe",
  mixed: "partly around, partly along the pipe",
};

export function orientationWords(o: Orientation | null): string {
  return o ? ORIENTATION_WORDS[o] : "unknown";
}

/** Where on the wall a clock hour is, seen looking down the pipe (12 = top). */
function wallSide(h: number): string {
  const hour = ((Math.round(h) % 12) + 12) % 12;
  if (hour === 0) return "top";
  if (hour === 6) return "bottom";
  if (hour === 3) return "right side";
  if (hour === 9) return "left side";
  if (hour < 3) return "upper right";
  if (hour < 6) return "lower right";
  if (hour < 9) return "lower left";
  return "upper left";
}

function hourText(h: number): string {
  const r = (Math.round(h * 2) / 2) % 12;
  const shown = r < 1 ? r + 12 : r;
  return Number.isInteger(shown) ? `${shown}` : `${Math.floor(shown)}:30`;
}

/** "≈ 3 o'clock (right side)"; null clock → "position on the pipe unknown". */
export function clockPhrase(c: Pick<Crack, "clock">): string {
  if (c.clock === null) return "position on the pipe unknown";
  return `≈ ${hourText(c.clock)} o'clock (${wallSide(c.clock)})`;
}

export function spanPhrase(c: Pick<Crack, "spanDeg">): string {
  return c.spanDeg === null ? "unknown" : `≈ ${Math.round(c.spanDeg)}° of the pipe's circle`;
}

export function metres(m: number): string {
  return `${m.toFixed(1)} m`;
}

export function approxLength(cm: number): string {
  return `≈ ${Math.round(cm)} cm`;
}

export function percent(x: number): string {
  return `${Math.round(x * 100)}%`;
}

export function clock(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function crackSentence(c: Crack): string {
  const where = `${metres(c.distanceM)} from the start`;
  if (c.needsReview) return `Possible crack, ${where}: needs expert review.`;
  return `${STATUS_LABEL[c.status]}: crack ${where}.`;
}

/** Results saved before the rating engine (feature 009) lack schemaVersion 2. */
export function isCurrentFormat(data: Pick<InspectionData, "inspection"> & Partial<InspectionData>): boolean {
  return data.inspection?.schemaVersion === 2 && !!data.pipe;
}

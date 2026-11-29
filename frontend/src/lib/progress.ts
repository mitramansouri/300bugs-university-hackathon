import type { JobState } from "../types";

export function stepFromStatus(stage: string, state?: JobState): number {
  if (state === "done" || stage === "done") return 3;
  if (stage === "uploading") return 0;
  if (stage === "locating cracks") return 2;
  return 1;
}

const STEP_STAGES = new Set(["queued", "uploading", "processing", "detecting cracks", "locating cracks", "done", "error"]);

/** The backend's stage text when it says more than the step label, e.g. "SAM 3.1 is finding cracks"
 * while a cloud model works (feature 010, spec FR-009). Null when there is nothing to add. */
export function stageDetail(stage: string | undefined | null): string | null {
  const text = (stage ?? "").trim();
  if (!text || STEP_STAGES.has(text.toLowerCase())) return null;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

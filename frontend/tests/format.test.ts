import { describe, expect, it } from "vitest";
import mock from "../src/mocks/inspection.json";
import {
  REPAIR_STATUSES,
  STATUS_LABEL,
  STATUS_TONE,
  clockPhrase,
  crackSentence,
  isCurrentFormat,
  orientationWords,
  spanPhrase,
} from "../src/lib/format";
import type { Crack, InspectionData } from "../src/types";

const base = (mock as unknown as InspectionData).cracks[0];

describe("status words (feature 009 FR-005a)", () => {
  it("uses the agreed plain words and colours", () => {
    expect(STATUS_LABEL).toEqual({
      ok: "OK, no action",
      monitor: "Keep an eye on it",
      plan_repair: "Plan a repair",
      urgent: "Urgent repair",
      escalate: "Needs expert review",
    });
    expect(STATUS_TONE.escalate).toBe("review");
    expect(REPAIR_STATUSES).toEqual(["plan_repair", "urgent"]);
  });
});

describe("position phrases", () => {
  it("marks clock positions as approximate and names the wall side", () => {
    expect(clockPhrase({ clock: 3 })).toBe("≈ 3 o'clock (right side)");
    expect(clockPhrase({ clock: 0 })).toBe("≈ 12 o'clock (top)");
    expect(clockPhrase({ clock: 0.5 })).toBe("≈ 12:30 o'clock (upper right)");
    expect(clockPhrase({ clock: 7.2 })).toBe("≈ 7 o'clock (lower left)");
    expect(clockPhrase({ clock: null })).toBe("position on the pipe unknown");
  });

  it("describes direction and spread in plain words", () => {
    expect(orientationWords("circumferential")).toBe("around the pipe");
    expect(orientationWords(null)).toBe("unknown");
    expect(spanPhrase({ spanDeg: 125.6 })).toBe("≈ 126° of the pipe's circle");
    expect(spanPhrase({ spanDeg: null })).toBe("unknown");
  });

  it("leads with the status for confident cracks and with review for unsure ones", () => {
    const sure: Crack = { ...base, status: "plan_repair", needsReview: false, clock: 3, distanceM: 2.4 };
    expect(crackSentence(sure)).toBe("Plan a repair: crack 2.4 m from the start.");
    expect(crackSentence({ ...sure, needsReview: true })).toBe("Possible crack, 2.4 m from the start: needs expert review.");
  });
});

describe("result format", () => {
  it("accepts the v2 mock and rejects results made before the rating engine", () => {
    expect(isCurrentFormat(mock as unknown as InspectionData)).toBe(true);
    const old = { inspection: { ...(mock as unknown as InspectionData).inspection, schemaVersion: undefined } };
    expect(isCurrentFormat(old as unknown as InspectionData)).toBe(false);
  });
});

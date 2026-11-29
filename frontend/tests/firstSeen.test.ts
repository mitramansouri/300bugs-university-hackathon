import { describe, expect, it } from "vitest";
import mock from "../src/mocks/inspection.json";
import { LABEL_GAP_PX, estimateLabelWidth, firstSeenLabels, type FirstSeenLabel } from "../src/lib/firstSeen";
import { clock } from "../src/lib/format";
import type { Crack, InspectionData } from "../src/types";

const demo = mock as unknown as InspectionData;
const base = demo.cracks[0];
const crack = (id: string, startSec: number): Crack => ({ ...base, id, startSec, timeSec: startSec + 0.5 });

/** data-model.md FirstSeenLabel invariants 1–5. */
function expectInvariants(labels: FirstSeenLabel[], input: Crack[], width: number) {
  const ids = labels.flatMap((l) => l.cracks.map((c) => c.id));
  expect(new Set(ids).size).toBe(ids.length); // no crack twice
  expect(new Set(ids)).toEqual(new Set(input.map((c) => c.id))); // every crack once
  const times = labels.map((l) => clock(l.timeSec));
  expect(new Set(times).size).toBe(times.length); // no repeated time text
  for (let i = 1; i < labels.length; i++) {
    expect(labels[i - 1].leftPx + labels[i - 1].widthPx + LABEL_GAP_PX).toBeLessThanOrEqual(labels[i].leftPx);
    expect(labels[i - 1].timeSec).toBeLessThanOrEqual(labels[i].timeSec);
  }
  for (const l of labels) {
    expect(l.leftPx).toBeGreaterThanOrEqual(0);
    if (width >= l.widthPx) expect(l.leftPx + l.widthPx).toBeLessThanOrEqual(width);
    expect(l.stemPx - l.leftPx).toBeGreaterThanOrEqual(0);
    expect(l.timeSec).toBe(l.cracks[0].startSec);
    expect(l.text.startsWith(clock(l.timeSec))).toBe(true);
  }
}

describe("first-seen labels (feature 011)", () => {
  it("gives no labels without cracks or before the bar is measured (invariant 6)", () => {
    expect(firstSeenLabels([], 10, 800)).toEqual([]);
    expect(firstSeenLabels([crack("C1", 1)], 10, 0)).toEqual([]);
  });

  it("shows one label per crack at its first-seen time, from startSec only", () => {
    const input = [crack("C1", 1.2), crack("C2", 30.4)];
    const labels = firstSeenLabels(input, 60, 800);
    expect(labels.map((l) => [l.text, l.key])).toEqual([["0:01", "C1"], ["0:30", "C2"]]);
    expect(labels[0].stemPx).toBeCloseTo((1.2 / 60) * 800);
    expect(labels[1].spoken).toBe("Crack C2 first seen at 0:30");
    expectInvariants(labels, input, 800);
  });

  it("never labels the same crack twice, even when it is listed twice (FR-002)", () => {
    const input = [crack("C1", 5), crack("C2", 40), crack("C1", 5)];
    const labels = firstSeenLabels(input, 60, 800);
    expect(labels).toHaveLength(2);
    expectInvariants(labels, input.slice(0, 2), 800);
  });

  it("shares one label between cracks first seen in the same second (FR-005)", () => {
    const input = [crack("C3", 10.9), crack("C1", 10.1), crack("C2", 10.1)];
    const [label, ...rest] = firstSeenLabels(input, 600, 2000);
    expect(rest).toEqual([]);
    expect(label.text).toBe("0:10"); // the count is in the hover text, not on the label
    expect(label.cracks.map((c) => c.id)).toEqual(["C1", "C2", "C3"]);
    expect(label.spoken).toBe("First seen: crack C1 at 0:10, crack C2 at 0:10, crack C3 at 0:10");
  });

  it("merges labels that would overlap and lists each crack's own time (FR-006, FR-008)", () => {
    const input = [crack("C1", 12), crack("C2", 13)];
    const labels = firstSeenLabels(input, 600, 800); // 1 s ≈ 1.3 px: the labels would collide
    expect(labels).toHaveLength(1);
    expect(labels[0].text).toBe("0:12");
    expect(labels[0].spoken).toBe("First seen: crack C1 at 0:12, crack C2 at 0:13");
  });

  it("keeps a label at the very end inside the bar, its stem on the moment", () => {
    const labels = firstSeenLabels([crack("C1", 59.9)], 60, 400);
    const w = estimateLabelWidth("0:59");
    expect(labels[0].leftPx).toBe(400 - w);
    expect(labels[0].stemPx).toBeCloseTo((59.9 / 60) * 400);
    expectInvariants(labels, [crack("C1", 59.9)], 400);
  });

  it("merges backwards when the right edge pushes a label onto its neighbour", () => {
    const input = [crack("C1", 56), crack("C2", 59.5)];
    const width = 1000; // 56 s → 933 px, but "0:56" must start by 1000 − w, close to C2's clamp
    const labels = firstSeenLabels(input, 60, width);
    expectInvariants(labels, input, width);
  });

  it("orders crack names naturally within a label (C2 before C10)", () => {
    const [label] = firstSeenLabels([crack("C10", 3), crack("C2", 3)], 10, 800);
    expect(label.cracks.map((c) => c.id)).toEqual(["C2", "C10"]);
  });

  it("keeps every invariant on dense data at phone width", () => {
    const input = Array.from({ length: 100 }, (_, i) => crack(`C${i + 1}`, (i * 37) % 60 + (i % 7) / 10));
    for (const width of [320, 600, 1400]) expectInvariants(firstSeenLabels(input, 60, width), input, width);
  });

  it("labels the demo inspection with bare times at its crack moments (SC-001, SC-002)", () => {
    const labels = firstSeenLabels(demo.cracks, demo.inspection.durationSec, 900);
    expect(labels.map((l) => l.text)).toEqual(["0:02", "0:04", "0:07", "0:08"]);
    expect(labels.map((l) => l.cracks[0].id)).toEqual(["C1", "C2", "C3", "C5"]);
    expect(labels[3].spoken).toContain("crack C5 at 0:08");
    expectInvariants(labels, demo.cracks, 900);
  });

  it("merges neighbouring seconds at phone width, keeping every crack in a label", () => {
    const labels = firstSeenLabels(demo.cracks, demo.inspection.durationSec, 320);
    expect(labels.map((l) => l.text)).toEqual(["0:02", "0:04", "0:07"]);
    expect(labels[2].spoken).toContain("crack C8 at 0:08");
    expectInvariants(labels, demo.cracks, 320);
  });

  it("never splits one second's cracks across labels", () => {
    // Bar too narrow for separate seconds: everything merges into one label.
    const labels = firstSeenLabels(demo.cracks, demo.inspection.durationSec, 120);
    expect(labels).toHaveLength(1);
    expect(labels[0].cracks).toHaveLength(8);
  });
});

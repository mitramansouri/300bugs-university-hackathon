import { describe, expect, it } from "vitest";
import { stageDetail, stepFromStatus } from "../src/lib/progress";

describe("stepFromStatus", () => {
  it("maps uploading, processing stages, and completion to the visible steps", () => {
    expect(stepFromStatus("uploading")).toBe(0);
    expect(stepFromStatus("queued", "queued")).toBe(1);
    expect(stepFromStatus("reading video", "processing")).toBe(1);
    expect(stepFromStatus("detecting cracks", "processing")).toBe(1);
    expect(stepFromStatus("encoding", "processing")).toBe(1);
    expect(stepFromStatus("rating cracks", "processing")).toBe(1); // feature 009: part of "Detecting cracks"
    expect(stepFromStatus("locating cracks", "processing")).toBe(2);
    expect(stepFromStatus("done", "done")).toBe(3);
  });

  it("keeps the SAM 3.1 stages in the Detecting cracks step (feature 010)", () => {
    for (const stage of ["sending video to SAM 3.1", "SAM 3.1 is finding cracks", "reading SAM 3.1 results", "preparing the videos"]) {
      expect(stepFromStatus(stage, "processing")).toBe(1);
    }
  });
});

describe("stageDetail", () => {
  it("shows stage texts that say more than the step label", () => {
    expect(stageDetail("SAM 3.1 is finding cracks")).toBe("SAM 3.1 is finding cracks");
    expect(stageDetail("sending video to SAM 3.1")).toBe("Sending video to SAM 3.1");
    expect(stageDetail("rating cracks")).toBe("Rating cracks");
  });

  it("adds nothing for the step labels themselves", () => {
    for (const stage of ["uploading", "queued", "detecting cracks", "locating cracks", "done", "", null, undefined]) {
      expect(stageDetail(stage)).toBeNull();
    }
  });
});

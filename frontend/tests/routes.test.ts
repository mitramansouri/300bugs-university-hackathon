import { describe, expect, it } from "vitest";
import { parseRoute } from "../src/lib/routes";

describe("parseRoute", () => {
  it("maps the supported hashes to their views", () => {
    expect(parseRoute("")).toEqual({ view: "start" });
    expect(parseRoute("#/")).toEqual({ view: "start" });
    expect(parseRoute("#/inspection/insp_1")).toEqual({
      view: "results",
      id: "insp_1",
      crackId: null,
    });
    expect(parseRoute("#/inspection/insp-1/C_2")).toEqual({
      view: "results",
      id: "insp-1",
      crackId: "C_2",
    });
    expect(parseRoute("#/detector")).toEqual({ view: "detector" });
    expect(parseRoute("#/help")).toEqual({ view: "help" });
  });

  it("falls back to the start view for malformed and unknown routes", () => {
    expect(parseRoute("#/inspection/invalid.id")).toEqual({ view: "start" });
    expect(parseRoute("#/unknown")).toEqual({ view: "start" });
  });
});

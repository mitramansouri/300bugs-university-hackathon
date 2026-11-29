import { describe, expect, it } from "vitest";
import { parseInline, parseMarkdown } from "../src/lib/markdown";

describe("assistant reply formatting", () => {
  it("turns **bold**, *italic* and `code` into marks, not raw symbols", () => {
    expect(parseInline("This is **urgent** and *rough*, see `C1`.")).toEqual([
      { kind: "text", text: "This is " },
      { kind: "bold", children: [{ kind: "text", text: "urgent" }] },
      { kind: "text", text: " and " },
      { kind: "italic", children: [{ kind: "text", text: "rough" }] },
      { kind: "text", text: ", see " },
      { kind: "code", text: "C1" },
      { kind: "text", text: "." },
    ]);
  });

  it("allows italics inside bold and __bold__", () => {
    expect(parseInline("**very *bad* crack** and __big__")).toEqual([
      { kind: "bold", children: [{ kind: "text", text: "very " }, { kind: "italic", children: [{ kind: "text", text: "bad" }] }, { kind: "text", text: " crack" }] },
      { kind: "text", text: " and " },
      { kind: "bold", children: [{ kind: "text", text: "big" }] },
    ]);
  });

  it("leaves snake_case, a lone * and unclosed ** as plain text", () => {
    expect(parseInline("plan_repair costs 2 * 3 €, **unclosed")).toEqual([{ kind: "text", text: "plan_repair costs 2 * 3 €, **unclosed" }]);
  });

  it("splits paragraphs, bullet lists, numbered lists and headings", () => {
    const blocks = parseMarkdown("## Next steps\nFirst line\nsecond line\n\n- **Spot repair**: small fix\n- Relining\n\n1. Call an inspector\n2. Get a quote");
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "paragraph", "list", "list"]);
    expect(blocks[1]).toMatchObject({ kind: "paragraph", lines: [[{ text: "First line" }], [{ text: "second line" }]] });
    expect(blocks[2]).toMatchObject({ kind: "list", ordered: false, items: [[{ kind: "bold" }, { text: ": small fix" }], [{ text: "Relining" }]] });
    expect(blocks[3]).toMatchObject({ kind: "list", ordered: true });
  });

  it("keeps plain replies as one paragraph", () => {
    expect(parseMarkdown("Not urgent.")).toEqual([{ kind: "paragraph", lines: [[{ kind: "text", text: "Not urgent." }]] }]);
  });
});

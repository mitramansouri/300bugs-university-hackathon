import { Fragment, type ReactNode } from "react";
import { parseMarkdown, type Inline } from "../lib/markdown";

function renderInline(parts: Inline[]): ReactNode[] {
  return parts.map((p, i) => {
    switch (p.kind) {
      case "text":
        return <Fragment key={i}>{p.text}</Fragment>;
      case "code":
        return <code key={i}>{p.text}</code>;
      case "bold":
        return <strong key={i}>{renderInline(p.children)}</strong>;
      case "italic":
        return <em key={i}>{renderInline(p.children)}</em>;
    }
  });
}

/** Assistant reply with real bold, italics and lists instead of raw ** and * marks. */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="md">
      {parseMarkdown(text).map((b, i) => {
        if (b.kind === "heading") return <p key={i} className="md-heading"><strong>{renderInline(b.children)}</strong></p>;
        if (b.kind === "list") {
          const items = b.items.map((item, j) => <li key={j}>{renderInline(item)}</li>);
          return b.ordered ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>;
        }
        return (
          <p key={i}>
            {b.lines.map((line, j) => (
              <Fragment key={j}>
                {j > 0 && <br />}
                {renderInline(line)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}

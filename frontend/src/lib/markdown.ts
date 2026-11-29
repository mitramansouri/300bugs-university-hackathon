// Small Markdown subset for assistant replies: paragraphs, "-"/"*" and "1." lists, "#" headings,
// **bold**, *italic*, `code`. Produces plain data; ChatPanel renders it with React elements, so the
// text is always escaped and no HTML from a reply ever reaches the page.

export type Inline =
  | { kind: "text"; text: string }
  | { kind: "bold"; children: Inline[] }
  | { kind: "italic"; children: Inline[] }
  | { kind: "code"; text: string };

export type Block =
  | { kind: "paragraph"; lines: Inline[][] }
  | { kind: "heading"; children: Inline[] }
  | { kind: "list"; ordered: boolean; items: Inline[][] };

// Order matters: ** before *, __ before _. Underscore emphasis only at word edges (snake_case stays).
const INLINE =
  /\*\*(.+?)\*\*|__(.+?)__|`([^`\n]+)`|\*(?!\s)([^*\n]+?)\*|(?<![\p{L}\p{N}])_(?!\s)([^_\n]+?)_(?![\p{L}\p{N}])/gu;

export function parseInline(text: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    const at = m.index ?? 0;
    if (at > last) out.push({ kind: "text", text: text.slice(last, at) });
    const [, bold1, bold2, code, italic1, italic2] = m;
    if (code !== undefined) out.push({ kind: "code", text: code });
    else if (bold1 !== undefined || bold2 !== undefined) out.push({ kind: "bold", children: parseInline(bold1 ?? bold2) });
    else out.push({ kind: "italic", children: parseInline(italic1 ?? italic2) });
    last = at + m[0].length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = [];
  let para: Inline[][] | null = null;
  let list: Extract<Block, { kind: "list" }> | null = null;
  const close = () => {
    para = null;
    list = null;
  };

  for (const raw of source.replace(/\r\n?/g, "\n").split("\n")) {
    const line = raw.trimEnd();
    if (!line.trim()) {
      close();
      continue;
    }
    const heading = HEADING.exec(line);
    const bullet = BULLET.exec(line);
    const numbered = bullet ? null : NUMBERED.exec(line);
    if (heading) {
      close();
      blocks.push({ kind: "heading", children: parseInline(heading[1]) });
    } else if (bullet || numbered) {
      const ordered = !!numbered;
      if (!list || list.ordered !== ordered) {
        para = null;
        list = { kind: "list", ordered, items: [] };
        blocks.push(list);
      }
      list.items.push(parseInline((bullet ?? numbered)![1]));
    } else if (list && /^\s{2,}/.test(raw)) {
      // An indented line continues the previous list item.
      const item = list.items[list.items.length - 1];
      item.push({ kind: "text", text: " " }, ...parseInline(line.trim()));
    } else {
      list = null;
      if (!para) {
        para = [];
        blocks.push({ kind: "paragraph", lines: para });
      }
      para.push(parseInline(line.trim()));
    }
  }
  return blocks;
}

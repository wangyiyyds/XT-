export type MarkdownInlineToken =
  | { type: "text" | "strong" | "emphasis" | "code"; content: string }
  | { type: "link"; content: string; href: string }
  | { type: "break"; content: "" };

export type MarkdownBlock =
  | { type: "heading"; level: number; content: string }
  | { type: "paragraph" | "quote"; content: string }
  | { type: "list"; ordered: boolean; items: string[] }
  | { type: "code"; content: string; language: string }
  | { type: "rule" };

function appendText(tokens: MarkdownInlineToken[], content: string) {
  if (!content) return;
  const previous = tokens.at(-1);
  if (previous?.type === "text") {
    previous.content += content;
  } else {
    tokens.push({ type: "text", content });
  }
}

export function safeMarkdownHref(value: string): string | null {
  const href = value.trim().replace(/[\u0000-\u001f\u007f]/g, "");
  if (!href) return null;
  if (/^(?:#|\/|\.\/|\.\.\/)/.test(href)) return href;
  if (/^(?:https?:|mailto:)/i.test(href)) return href;
  return null;
}

export function parseInlineMarkdown(source: string): MarkdownInlineToken[] {
  const tokens: MarkdownInlineToken[] = [];
  let cursor = 0;

  while (cursor < source.length) {
    if (source[cursor] === "\n") {
      tokens.push({ type: "break", content: "" });
      cursor += 1;
      continue;
    }

    const strongMarker = source.startsWith("**", cursor)
      ? "**"
      : source.startsWith("__", cursor)
        ? "__"
        : null;
    if (strongMarker) {
      const end = source.indexOf(strongMarker, cursor + 2);
      if (end > cursor + 2) {
        tokens.push({
          type: "strong",
          content: source.slice(cursor + 2, end),
        });
        cursor = end + 2;
        continue;
      }
    }

    if (source[cursor] === "`") {
      const end = source.indexOf("`", cursor + 1);
      if (end > cursor + 1) {
        tokens.push({ type: "code", content: source.slice(cursor + 1, end) });
        cursor = end + 1;
        continue;
      }
    }

    if (source[cursor] === "[") {
      const labelEnd = source.indexOf("]", cursor + 1);
      if (labelEnd > cursor + 1 && source[labelEnd + 1] === "(") {
        const hrefEnd = source.indexOf(")", labelEnd + 2);
        if (hrefEnd > labelEnd + 2) {
          const label = source.slice(cursor + 1, labelEnd);
          const href = safeMarkdownHref(source.slice(labelEnd + 2, hrefEnd));
          if (href) {
            tokens.push({ type: "link", content: label, href });
            cursor = hrefEnd + 1;
            continue;
          }
        }
      }
    }

    const emphasisMarker = source[cursor] === "*" || source[cursor] === "_"
      ? source[cursor]
      : null;
    if (emphasisMarker) {
      const end = source.indexOf(emphasisMarker, cursor + 1);
      if (end > cursor + 1) {
        tokens.push({
          type: "emphasis",
          content: source.slice(cursor + 1, end),
        });
        cursor = end + 1;
        continue;
      }
    }

    let next = cursor + 1;
    while (next < source.length && !"\n*_`[".includes(source[next])) next += 1;
    appendText(tokens, source.slice(cursor, next));
    cursor = next;
  }

  return tokens;
}

function startsBlock(line: string): boolean {
  return (
    /^#{1,6}\s+/.test(line)
    || /^\s*[-*+]\s+/.test(line)
    || /^\s*\d+\.\s+/.test(line)
    || /^\s*>\s?/.test(line)
    || /^\s*```/.test(line)
    || /^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)
  );
}

export function parseMarkdownBlocks(source: string): MarkdownBlock[] {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const blocks: MarkdownBlock[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }

    const fence = line.match(/^\s*```\s*([^\s`]*)\s*$/);
    if (fence) {
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) {
        codeLines.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) index += 1;
      blocks.push({
        type: "code",
        content: codeLines.join("\n"),
        language: fence[1] || "",
      });
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      blocks.push({
        type: "heading",
        level: heading[1].length,
        content: heading[2].trim(),
      });
      index += 1;
      continue;
    }

    if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)) {
      blocks.push({ type: "rule" });
      index += 1;
      continue;
    }

    const unordered = line.match(/^\s*[-*+]\s+(.+)$/);
    const ordered = line.match(/^\s*\d+\.\s+(.+)$/);
    if (unordered || ordered) {
      const isOrdered = Boolean(ordered);
      const items: string[] = [];
      while (index < lines.length) {
        const item = lines[index].match(
          isOrdered ? /^\s*\d+\.\s+(.+)$/ : /^\s*[-*+]\s+(.+)$/,
        );
        if (!item) break;
        items.push(item[1].trim());
        index += 1;
      }
      blocks.push({ type: "list", ordered: isOrdered, items });
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      const quoteLines: string[] = [];
      while (index < lines.length) {
        const quote = lines[index].match(/^\s*>\s?(.*)$/);
        if (!quote) break;
        quoteLines.push(quote[1]);
        index += 1;
      }
      blocks.push({ type: "quote", content: quoteLines.join("\n") });
      continue;
    }

    const paragraph: string[] = [line.trim()];
    index += 1;
    while (
      index < lines.length
      && lines[index].trim()
      && !startsBlock(lines[index])
    ) {
      paragraph.push(lines[index].trim());
      index += 1;
    }
    blocks.push({ type: "paragraph", content: paragraph.join("\n") });
  }

  return blocks;
}

function inlineMarkdownToPlainText(source: string): string {
  return parseInlineMarkdown(source)
    .map((token) => (token.type === "break" ? "\n" : token.content))
    .join("");
}

export function markdownToPlainText(source: string): string {
  return parseMarkdownBlocks(source)
    .flatMap((block) => {
      if (block.type === "rule") return [];
      if (block.type === "code") return [block.content];
      if (block.type === "list") {
        return block.items.map((item, index) => {
          const marker = block.ordered ? `${index + 1}. ` : "- ";
          return `${marker}${inlineMarkdownToPlainText(item)}`;
        });
      }
      return [inlineMarkdownToPlainText(block.content)];
    })
    .join("\n\n")
    .trim();
}

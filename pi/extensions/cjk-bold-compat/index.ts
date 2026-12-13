// @version 0.1.0
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Marked, type Token } from "@earendil-works/pi-tui";

const parser = new Marked({ gfm: true });

/**
 * Display-only workaround for pi-better-render's missing CJK emphasis rule.
 * Only repair **Chinese label：**Chinese prose. This deliberately does not
 * implement general CJK emphasis; upstream should use marked-cjk-friendly.
 * Token boundaries keep code, HTML, links, images and escapes untouched.
 */
export function normalizeCjkBold(markdown: string): string {
  if (!markdown.includes("：**")) return markdown;
  const edits: { start: number; end: number; text: string }[] = [];

  function visit(tokens: Token[], source: string, base: number): void {
    let cursor = 0;
    for (const token of tokens) {
      const start = source.indexOf(token.raw, cursor);
      // Container raw text can differ from its children (e.g. quote prefixes).
      // Never guess offsets: leave an unalignable subtree unchanged.
      if (start < 0) return;
      cursor = start + token.raw.length;
      const offset = base + start;
      // The host lexer does not know better-render's math syntax; escapes
      // may split formula delimiters into separate inline tokens. Skip the
      // entire math-bearing container before descending, not just its leaves.
      if (/\$|\\[([]/.test(token.raw)) continue;
      if (token.type === "text" && !token.tokens) {
        const pattern = /(?<![\\*])\*\*([^*\\`\n\[\]<>$]+)：\*\*(?=\p{Script=Han})/gu;
        for (const match of token.raw.matchAll(pattern)) {
          if (!/\p{Script=Han}/u.test(match[1])) continue;
          edits.push({ start: offset + match.index!, end: offset + match.index! + match[0].length, text: `**${match[1]}**：` });
        }
      } else if (token.type === "list") {
        visit(token.items, token.raw, offset);
      } else if (["paragraph", "heading", "text", "list_item", "blockquote", "strong", "em", "del"].includes(token.type) && token.tokens) {
        visit(token.tokens, token.raw, offset);
      }
    }
  }

  visit(parser.lexer(markdown), markdown, 0);
  // Reverse offsets preserve every byte outside the repaired boundaries.
  for (const edit of edits.sort((a, b) => b.start - a.start)) {
    markdown = markdown.slice(0, edit.start) + edit.text + markdown.slice(edit.end);
  }
  return markdown;
}

export default function (pi: ExtensionAPI): void {
  pi.registerMarkdownTransformer(normalizeCjkBold, { messageTypes: ["assistant"] });
}

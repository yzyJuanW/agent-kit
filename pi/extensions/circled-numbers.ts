// @version 0.1.1
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

/** Some terminals clip circled digits to Pi's single-column allocation.
 * Replace standalone labels before layout, including in fenced flow diagrams.
 * Chinese headings often omit spaces or wrap labels in Markdown emphasis.
 */
export default function (pi: ExtensionAPI): void {
  pi.registerMarkdownTransformer(
    markdown => markdown.replace(/(?<![^\s\p{Script=Han}*_：、，。；！？（])[⓪①-⑳](?![^\s\p{Script=Han}*_：、，。；！？）:])/gu, digit => `(${digit.normalize("NFKC")})`),
    { messageTypes: ["assistant"] },
  );
}

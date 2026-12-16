// @version 0.1.0
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

/** Some terminals clip circled digits to Pi's single-column allocation.
 * Replace standalone labels before layout, including in fenced flow diagrams.
 * Embedded literals and URL components normally have non-space neighbours.
 */
export default function (pi: ExtensionAPI): void {
  pi.registerMarkdownTransformer(
    markdown => markdown.replace(/(?<!\S)[⓪①-⑳](?!\S)/gu, digit => `(${digit.normalize("NFKC")})`),
    { messageTypes: ["assistant"] },
  );
}

// @version 0.2.0
import { stripFrontmatter, type ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { readFile } from "node:fs/promises";
import { dirname } from "node:path";

/** Inline $skill mentions reuse Pi's discovered commands and native skill expansion.
 * Only standalone mentions are recognized; $HOME, escaped dollars and unknown names stay literal.
 * Multiple skills expand in mention order using Pi's native skill-block format.
 * Repeated mentions load once; relative references resolve against each skill's directory.
 */
export default function (pi: ExtensionAPI) {
	const skills = () => pi.getCommands().filter((command) => command.source === "skill");

	pi.on("session_start", (_event, ctx) => {
		if (ctx.mode !== "tui") return;
		ctx.ui.addAutocompleteProvider((current) => ({
			triggerCharacters: ["$"],
			async getSuggestions(lines, cursorLine, cursorCol, options) {
				const before = (lines[cursorLine] ?? "").slice(0, cursorCol);
				const match = before.match(/(?:^|[ \t])\$([a-z0-9-]*)$/);
				if (!match) return current.getSuggestions(lines, cursorLine, cursorCol, options);
				const query = match[1];
				return {
					prefix: `$${query}`,
					items: skills()
						.filter((skill) => skill.name.slice(6).includes(query))
						.map((skill) => ({
							value: `$${skill.name.slice(6)}`,
							label: `$${skill.name.slice(6)}`,
							description: skill.description,
						})),
				};
			},
			applyCompletion(lines, cursorLine, cursorCol, item, prefix) {
				return current.applyCompletion(lines, cursorLine, cursorCol, item, prefix);
			},
			shouldTriggerFileCompletion(lines, cursorLine, cursorCol) {
				return current.shouldTriggerFileCompletion?.(lines, cursorLine, cursorCol) ?? true;
			},
		}));
	});

	pi.on("input", async (event, ctx) => {
		if (event.source !== "interactive") return;
		const known = new Set(skills().map((skill) => skill.name.slice(6)));
		const mentions = [...event.text.matchAll(/(?:^|\s)\$([a-z0-9-]+)(?=$|\s|[，。！？、,;:!?])/g)]
			.filter((match) => known.has(match[1]));
		const names = [...new Set(mentions.map((match) => match[1]))];
		if (!names.length) return;
		// Keep the native path for a single skill. Pi only expands one leading /skill command,
		// so multiple mentions need their own blocks rather than chained slash commands.
		if (names.length === 1) {
			return { action: "transform", text: `/skill:${names[0]} ${event.text}`, images: event.images };
		}
		const commands = skills();
		const blocks: string[] = [];
		for (const name of names) {
			const command = commands.find((skill) => skill.name === `skill:${name}`)!;
			const path = command.sourceInfo.path;
			try {
				const body = stripFrontmatter(await readFile(path, "utf8")).trim();
				blocks.push(`<skill name="${name}" location="${path}">\nReferences are relative to ${dirname(path)}.\n\n${body}\n</skill>`);
			} catch (error) {
				// Never submit a partially loaded set of instructions.
				ctx.ui.notify(`加载 skill ${name} 失败 (${path}): ${error instanceof Error ? error.message : String(error)}`, "error");
				ctx.ui.setEditorText(event.text);
				return { action: "handled" };
			}
		}
		return { action: "transform", text: `${blocks.join("\n\n")}\n\n${event.text}`, images: event.images };
	});
}

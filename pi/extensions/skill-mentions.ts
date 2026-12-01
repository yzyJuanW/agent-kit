import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

/** Inline $skill mentions reuse Pi's discovered commands and native skill expansion.
 * Only standalone mentions are recognized; $HOME, escaped dollars and unknown names stay literal.
 * One skill per message: native /skill expansion owns file reading, errors and relative paths.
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

	pi.on("input", (event, ctx) => {
		if (event.source !== "interactive") return;
		const known = new Set(skills().map((skill) => skill.name.slice(6)));
		const mentions = [...event.text.matchAll(/(?:^|\s)\$([a-z0-9-]+)(?=$|\s|[，。！？、,;:!?])/g)]
			.filter((match) => known.has(match[1]));
		const names = [...new Set(mentions.map((match) => match[1]))];
		if (!names.length) return;
		if (names.length > 1) {
			ctx.ui.notify("每条消息暂支持一个 $skill；请拆分请求。", "warning");
			ctx.ui.setEditorText(event.text);
			return { action: "handled" };
		}
		// Transform before Pi's native skill expansion; preserve images and the original request.
		return { action: "transform", text: `/skill:${names[0]} ${event.text}`, images: event.images };
	});
}

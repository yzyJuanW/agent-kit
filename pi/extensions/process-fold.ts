// @version 0.2.0
/**
 * Experimental display-only process folding. Load with `pi -e ./pi/extensions/process-fold.ts`.
 * Uses public renderer hooks only: no tool overrides or transcript edits.
 * Display preferences are saved separately in the active agent directory's process-fold.json.
 * A group's first tool is its display anchor; subsequent tools return zero lines.
 * Thinking-only groups have no tool anchor and appear in a widget above the editor instead.
 */
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { stripVTControlCharacters } from "node:util";
import { getAgentDir, getMarkdownTheme, getSettingsListTheme, type ExtensionAPI, type ExtensionContext, type Theme } from "@earendil-works/pi-coding-agent";
import type { AgentMessage } from "@earendil-works/pi-agent-core";
import { Container, Markdown, MouseRegion, SettingsList, Text, truncateToWidth, wrapTextWithAnsi } from "@earendil-works/pi-tui";

type Thought = { type: "thinking"; text: string };
type Call = { type: "tool"; id: string; name: string; args: unknown; output: string; done: boolean; error: boolean };
type Group = { number: number; items: (Thought | Call)[]; anchor?: string; expanded?: boolean };
type Mode = "fold" | "answers" | "full";

/** Incremental projection of message content. Partial assistant snapshots update existing items. */
export class ProcessLog {
	groups: Group[] = [];
	tools = new Map<string, { group: Group; call: Call }>();
	current?: Group;
	private slots = new Map<number, Thought | Call | "text">();

	begin() { this.slots.clear(); }
	boundary() { this.current = undefined; }
	private group() {
		if (!this.current) {
			this.current = { number: this.groups.length + 1, items: [] };
			this.groups.push(this.current);
		}
		return this.current;
	}
	observe(message: AgentMessage) {
		if (message.role === "toolResult") {
			this.result(message.toolCallId, message.content, message.isError);
			return;
		}
		if (message.role !== "assistant") {
			this.boundary();
			return;
		}
		message.content.forEach((block, index) => {
			const previous = this.slots.get(index);
			if (block.type === "text" && block.text.trim()) {
				if (!previous) { this.boundary(); this.slots.set(index, "text"); }
			} else if (block.type === "thinking" && block.thinking.trim()) {
				if (previous && previous !== "text" && previous.type === "thinking") previous.text = block.thinking;
				else if (!previous) {
					const thought: Thought = { type: "thinking", text: block.thinking };
					this.group().items.push(thought);
					this.slots.set(index, thought);
				}
			} else if (block.type === "toolCall") {
				let entry = this.tools.get(block.id);
				if (!entry) {
					const group = this.group();
					const call: Call = { type: "tool", id: block.id, name: block.name, args: block.arguments, output: "", done: false, error: false };
					group.anchor ??= block.id;
					group.items.push(call);
					entry = { group, call };
					this.tools.set(block.id, entry);
				}
				entry.call.args = block.arguments;
				this.slots.set(index, entry.call);
			}
		});
	}
	result(id: string, content: { type: string; text?: string }[], error: boolean, done = true) {
		const entry = this.tools.get(id);
		if (!entry) return;
		entry.call.output = content.map((block) => block.type === "text" ? block.text : `[${block.type}]`).join("\n");
		entry.call.error = error;
		entry.call.done = done;
	}
}

/** Limit physical terminal lines, not source lines; never split ANSI/wide characters by hand. */
export function groupLines(group: Group, mode: Mode, limit: number, expanded: boolean, width: number): string[] {
	const calls = group.items.filter((item): item is Call => item.type === "tool");
	const errors = calls.filter((call) => call.error).length;
	if (mode === "answers" && !errors) return [];
	const open = mode !== "answers" && (group.expanded ?? (mode === "full" || expanded));
	const status = errors ? `${errors} 个失败` : calls.some((call) => !call.done) ? "进行中" : "已记录";
	const header = `${open ? "▾" : "▸"} 过程 #${group.number} · ${calls.length} 次工具调用 · ${status} · /process toggle ${group.number}`;
	if (mode === "answers") return [truncateToWidth(header, width)];
	// Reuse Pi's Markdown parser/theme, including strong text, lists and code. Render
	// each thought separately so adjacent blocks cannot concatenate Markdown markers.
	const thinkingLines = (text: string, plain = false) => new Markdown(text, 0, 0, plain ? {
		...getMarkdownTheme(),
		// Native Markdown deliberately draws fences and deep-heading prefixes. Hide
		// those semantic decorations for previews, not literal hashes in code/text.
		heading: (value) => stripVTControlCharacters(value).replace(/^#{3,6} $/, ""),
		codeBlockBorder: () => "",
		highlightCode: undefined,
	} : getMarkdownTheme()).render(width);
	if (open) {
		const detail = group.items.flatMap((item) => item.type === "thinking"
			? [truncateToWidth("思考", width), ...thinkingLines(item.text)]
			: [`${item.error ? "✗" : item.done ? "✓" : "…"} ${item.name}`, JSON.stringify(item.args, null, 2), item.output]
				.flatMap((line) => wrapTextWithAnsi(line, width)));
		return [truncateToWidth(header, width), ...detail];
	}
	if (limit === 1) return [truncateToWidth(header, width)];
	const activity = group.items.slice(-(limit - 1)).map((item) => item.type === "thinking"
		? `思考：${thinkingLines(item.text, true).map(stripVTControlCharacters).join(" ").replace(/\s+/g, " ").trim()}`
		: `${item.error ? "✗" : item.done ? "✓" : "…"} ${item.name} ${JSON.stringify(item.args)}`);
	return [header, ...activity].map((line) => truncateToWidth(line, width));
}

export default function (pi: ExtensionAPI) {
	let log = new ProcessLog();
	let mode: Mode = "fold";
	let limit = 3;
	// Reload constructs transcript rows before session_start. Keep their group renderers
	// attached while mode is still unknown; session_start fills the log and invalidates them.
	let active: boolean | undefined;
	let context: ExtensionContext;
	// Resolve at use time so --agent-dir profiles stay isolated. Do not change Pi's settings.json.
	const preferencesPath = () => join(getAgentDir(), "process-fold.json");
	const loadPreferences = (ctx: ExtensionContext) => {
		mode = "fold";
		limit = 3;
		try {
			const saved = JSON.parse(readFileSync(preferencesPath(), "utf8"));
			if (!saved || !["fold", "answers", "full"].includes(saved.mode) || !Number.isSafeInteger(saved.lines) || saved.lines < 1) {
				throw new Error("需要合法的 mode（fold/answers/full）和正整数 lines");
			}
			mode = saved.mode;
			limit = saved.lines;
		} catch (error) {
			if ((error as NodeJS.ErrnoException).code !== "ENOENT") {
				ctx.ui.notify(`无法读取 ${preferencesPath()}，本次使用默认显示设置：${String(error)}`, "warning");
			}
		}
	};
	const savePreferences = (ctx: ExtensionContext) => {
		const path = preferencesPath();
		try {
			mkdirSync(dirname(path), { recursive: true });
			// Replace only a complete file: other Pi instances never read half-written JSON.
			const temporary = `${path}.${process.pid}.tmp`;
			writeFileSync(temporary, `${JSON.stringify({ mode, lines: limit }, null, 2)}\n`);
			renameSync(temporary, path);
		} catch (error) {
			ctx.ui.notify(`过程显示已在本次会话生效，但无法保存到 ${path}：${String(error)}`, "error");
		}
	};
	const invalidators = new Map<string, () => void>();
	const empty = { render: () => [], invalidate() {} };
	const component = (group: Group, theme: Theme, expanded?: boolean) => new MouseRegion({
		render(width: number) { return groupLines(group, mode, limit, expanded ?? context.ui.getToolsExpanded(), width).map((line) => theme.fg("muted", line)); },
		invalidate() {},
	}, (event) => {
		if (event.type !== "click" || event.button !== "left") return;
		if (event.y === 0 && mode !== "answers") toggleGroup(group, expanded ?? context.ui.getToolsExpanded());
		// Consume body clicks too: Pi's enclosing tool region otherwise toggles just
		// the anchor tool. Drags/wheel remain available for selection and scrolling.
		return { handled: true };
	});
	const refresh = () => {
		if (!active) return;
		for (const invalidate of [...invalidators.values()]) invalidate();
		// No transcript renderer exists for native thinking blocks. A tool-less latest group
		// therefore uses a widget; groups with tools stay at their first tool's original position.
		const latest = log.groups.at(-1);
		context.ui.setWidget("process-fold", latest && !latest.anchor
			? (_tui, theme) => component(latest, theme) : undefined);
	};
	// Selecting a global mode establishes fresh defaults; clicks only override one
	// group until that selection or a session rebuild, and never touch preferences.
	const setMode = (value: Mode) => {
		mode = value;
		for (const group of log.groups) group.expanded = undefined;
	};
	const toggleGroup = (group: Group, expanded = context.ui.getToolsExpanded()) => {
		group.expanded = !(group.expanded ?? (mode === "full" || expanded));
		refresh();
	};
	const rebuild = (_event: unknown, ctx: ExtensionContext) => {
		active = ctx.mode === "tui";
		if (!active) return;
		context = ctx;
		log = new ProcessLog();
		for (const entry of ctx.sessionManager.getBranch()) {
			if (entry.type !== "message") continue;
			log.begin();
			log.observe(entry.message);
		}
		// Empty labels remove native hidden-thinking blocks including their spacing.
		// If thinking is visible, the transformer below hides its text but Pi retains separators.
		ctx.ui.setHiddenThinkingLabel("");
		refresh();
	};
	pi.on("session_start", (event, ctx) => {
		if (ctx.mode === "tui") loadPreferences(ctx);
		rebuild(event, ctx);
	});
	pi.on("session_tree", rebuild);
	pi.on("session_compact", rebuild);
	pi.on("message_start", (event) => {
		if (!active) return;
		if (event.message.role === "assistant") log.begin();
		log.observe(event.message);
		refresh();
	});
	const observeMessage = (event: { message: AgentMessage }) => {
		if (!active) return;
		log.observe(event.message);
		refresh();
	};
	pi.on("message_update", observeMessage);
	pi.on("message_end", observeMessage);
	pi.on("tool_execution_update", (event) => {
		if (!active) return;
		log.result(event.toolCallId, event.partialResult.content, false, false);
		refresh();
	});
	pi.on("tool_execution_end", (event) => {
		if (!active) return;
		log.result(event.toolCallId, event.result.content, event.isError);
		refresh();
	});
	pi.registerMarkdownTransformer((markdown) => active ? "" : markdown, { messageTypes: ["assistant-thinking"] });
	pi.registerToolRenderer((_name, next) => {
		if (active === false) return next();
		return {
			renderShell: "self",
			renderCall(_args, theme, ctx) {
				invalidators.set(ctx.toolCallId, ctx.invalidate);
				const entry = log.tools.get(ctx.toolCallId);
				if (!entry || entry.group.anchor !== ctx.toolCallId) return empty;
				return component(entry.group, theme, ctx.expanded);
			},
			renderResult() { return empty; },
		};
	});
	pi.registerShortcut("alt+o", {
		description: "展开／折叠最新过程组",
		handler: async (ctx) => {
			if (!active || ctx.mode !== "tui" || mode === "answers") return;
			const group = log.groups.at(-1);
			if (!group) { ctx.ui.notify("未找到过程组", "warning"); return; }
			// Like a header click, this is temporary and never changes saved preferences.
			toggleGroup(group);
		},
	});
	pi.registerCommand("process", {
		description: "打开过程显示设置；也可用 fold | answers | full | lines N | toggle [组号]",
		handler: async (args, ctx) => {
			if (ctx.mode !== "tui") return;
			if (!args.trim()) {
				await ctx.ui.custom<void>((tui, theme, _keybindings, done) => {
					const modes: Record<Mode, string> = { fold: "折叠过程", answers: "仅看回答", full: "完整过程" };
					// Reuse Pi's settings list: changes apply immediately; Escape only closes it.
					// Keep arbitrary values set via /process lines N among the menu's presets.
					const list = new SettingsList([
						{ id: "mode", label: "显示模式", description: "仅看回答仍保留工具失败提示；不会隐藏普通正文中的过程旁白。", currentValue: modes[mode], values: Object.values(modes) },
						{ id: "lines", label: "折叠行数", description: "包含标题，仅折叠模式生效；任意正整数可用 /process lines N 设置。", currentValue: String(limit), values: [...new Set([1, 2, 3, 5, 8, 10, limit])].sort((a, b) => a - b).map(String) },
					], 5, getSettingsListTheme(), (id, value) => {
						if (id === "mode") setMode((Object.keys(modes) as Mode[]).find((key) => modes[key] === value)!);
						else if (id === "lines") limit = Number(value);
						savePreferences(ctx);
						refresh();
					}, () => done());
					const container = new Container();
					container.addChild(new Text(theme.fg("accent", theme.bold("过程显示设置（全局自动保存）")), 0, 0));
					container.addChild(list);
					return {
						capturesViewportInput: list.capturesViewportInput,
						render: (width) => container.render(width),
						invalidate: () => container.invalidate(),
						handleMouse: (event) => container.handleMouse(event),
						handleInput(data) { list.handleInput(data); tui.requestRender(); },
					};
				});
				return;
			}
			const [action, value] = args.trim().split(/\s+/);
			if (action === "fold" || action === "answers" || action === "full") setMode(action);
			else if (action === "lines" && /^\d+$/.test(value ?? "") && Number(value) >= 1 && Number.isSafeInteger(Number(value))) limit = Number(value);
			else if (action === "toggle") {
				const group = value ? log.groups.find((item) => String(item.number) === value) : log.groups.at(-1);
				if (!group) { ctx.ui.notify("未找到过程组", "warning"); return; }
				toggleGroup(group);
				return;
			} else {
				ctx.ui.notify(`当前 ${mode}，${limit} 行；/process fold|answers|full|lines N|toggle [组号]`, "info");
				return;
			}
			savePreferences(ctx);
			refresh();
		},
	});
	pi.on("session_shutdown", () => {
		if (!active) return;
		context.ui.setWidget("process-fold", undefined);
		context.ui.setHiddenThinkingLabel();
		invalidators.clear();
		active = false;
	});
}

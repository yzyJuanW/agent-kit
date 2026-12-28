// Run: node tests/process-fold.mjs. Uses installed Pi components, no model/network/global config.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";
import { stripVTControlCharacters } from "node:util";

// Every instance, including failure tests, must stay away from the real agent profile.
const originalAgentDir = process.env.PI_CODING_AGENT_DIR;
const agentDir = mkdtempSync(join(tmpdir(), "process-fold-unit-"));
const preferences = join(agentDir, "process-fold.json");
process.env.PI_CODING_AGENT_DIR = agentDir;
process.on("exit", () => {
	if (originalAgentDir === undefined) delete process.env.PI_CODING_AGENT_DIR;
	else process.env.PI_CODING_AGENT_DIR = originalAgentDir;
	rmSync(agentDir, { recursive: true, force: true });
});

const root = process.env.PI_PACKAGE_ROOT || join(execFileSync("npm", ["root", "-g"], { encoding: "utf8" }).trim(), "@earendil-works/pi-coding-agent");
// This test process has no terminal, but it must observe the real bold ANSI style.
process.env.FORCE_COLOR = "1";
const require = createRequire(join(root, "package.json"));
const { createJiti } = require("jiti");
const tuiPath = require.resolve("@earendil-works/pi-tui");
const jiti = createJiti(import.meta.url, { alias: { "@earendil-works/pi-tui": tuiPath, "@earendil-works/pi-coding-agent": join(root, "dist/index.js") } });
const { default: extension, ProcessLog, groupLines } = await jiti.import(resolve("pi/extensions/process-fold.ts"));
const { visibleWidth } = await jiti.import(tuiPath);
const { ToolExecutionComponent } = await import(join(root, "dist/modes/interactive/components/tool-execution.js"));
const { AssistantMessageComponent } = await import(join(root, "dist/modes/interactive/components/assistant-message.js"));
const { initTheme } = await import(join(root, "dist/modes/interactive/theme/theme.js"));
initTheme("dark");
const { theme: realTheme } = await import(join(root, "dist/modes/interactive/theme/theme.js"));
const thought = (thinking) => ({ type: "thinking", thinking });
const call = (id, name = "read") => ({ type: "toolCall", id, name, arguments: { path: "中文/文件.ts" } });
const assistant = (...content) => ({ role: "assistant", content, stopReason: "toolUse", timestamp: 1 });
const result = (toolCallId, text, isError = false) => ({ role: "toolResult", toolCallId, toolName: "read", content: [{ type: "text", text }], isError, timestamp: 2 });

const log = new ProcessLog();
log.observe(assistant(thought("先查")));
log.observe(assistant(thought("先查看实现"), call("a")));
log.observe(assistant(thought("先查看实现"), call("a"), call("b", "mcp__custom")));
assert.equal(log.groups.length, 1);
assert.equal(log.groups[0].items.length, 3, "stream snapshots must not duplicate items");
assert.equal(log.groups[0].items[0].text, "先查看实现");
log.observe(result("b", "failed", true));
log.observe(result("a", "line 1\nline 2"));
log.begin();
log.observe(assistant(thought("继续检查"), call("c")));
assert.equal(log.groups.length, 1, "tool result and model turn boundaries do not split a process");
log.begin();
log.observe(assistant({ type: "text", text: "正常回答" }, thought("再次思考"), call("d")));
assert.equal(log.groups.length, 2, "normal text ends the preceding process");
assert.equal(log.groups[1].anchor, "d");
for (const width of [1, 8, 20, 80, 160]) {
	for (const limit of [1, 3, 5]) {
		const lines = groupLines(log.groups[0], "fold", limit, false, width);
		assert.ok(lines.length <= limit);
		assert.ok(lines.every((line) => visibleWidth(line) <= width));
	}
}
assert.equal(groupLines(log.groups[0], "answers", 3, false, 160).length, 1, "errors stay visible");
assert.deepEqual(groupLines(log.groups[1], "answers", 3, false, 160), []);
assert.match(groupLines(log.groups[0], "full", 3, false, 160).join("\n"), /line 1\nline 2/);

const events = {}, commands = {}, shortcuts = {};
let resolver, transformer, widget, redraws = 0, label;
let branch = [
	{ type: "message", message: assistant(thought("先查看实现"), call("a"), call("b")) },
	{ type: "message", message: result("a", "unique-output-a") },
	{ type: "message", message: result("b", "unique-output-b") },
	{ type: "message", message: assistant({ type: "text", text: "最终回答" }) },
];
const original = JSON.stringify(branch);
const notices = [];
const theme = { fg: (_token, text) => text, bold: (text) => text };
const ctx = {
	mode: "tui", sessionManager: { getBranch: () => branch },
	ui: { setWidget: (_name, value) => { widget = value; }, setHiddenThinkingLabel: (value) => { label = value; }, getToolsExpanded: () => false, notify(message, level) { notices.push({ message, level }); } },
};
extension({
	on(name, handler) { events[name] = handler; },
	registerCommand(name, def) { commands[name] = def.handler; },
	registerShortcut(key, def) { shortcuts[key] = def.handler; },
	registerToolRenderer(value) { resolver = value; },
	registerMarkdownTransformer(value, options) { transformer = value; assert.deepEqual(options.messageTypes, ["assistant-thinking"]); },
});
// Pi's reload path constructs transcript rows before session_start is delivered.
const earlyRow = new ToolExecutionComponent("read", "a", {}, { showImages: false }, resolver("read", () => undefined), { requestRender() {} }, process.cwd());
assert.deepEqual(earlyRow.render(160), []);
events.session_start({}, ctx);
assert.match(earlyRow.render(160).join("\n"), /2 次工具调用/, "rows constructed before startup must adopt the restored projection");
assert.ok(!existsSync(preferences), "startup with no preferences must not write a file");
assert.equal(label, "");
assert.equal(transformer("native thinking"), "");
const definitions = ["read", "mcp__unknown"].map((name) => resolver(name, () => assert.fail("should use group renderer")));
const ui = { requestRender() { redraws++; } };
const rows = ["a", "b"].map((id, index) => new ToolExecutionComponent(index ? "mcp__unknown" : "read", id, { path: "中文/文件.ts" }, { showImages: false }, definitions[index], ui, process.cwd()));
// Headers are interactive even while a tool has no result yet; a second click keeps
// the same header available and collapses only this group, without saving preferences.
const clickHeader = (row) => {
	const lines = row.render(160);
	return row.handleMouse({ type: "click", button: "left", x: 0, y: 1, width: 160, height: lines.length });
};
assert.equal(clickHeader(rows[0])?.handled, true, "running group header must handle clicks");
assert.match(rows[0].render(160).join("\n"), /unique-output-b/);
assert.equal(clickHeader(rows[0])?.handled, true);
assert.match(rows[0].render(160).join("\n"), /▸ 过程/);
assert.doesNotMatch(rows[0].render(160).join("\n"), /unique-output-b/);
assert.ok(!existsSync(preferences), "mouse expansion must not write preferences");
assert.deepEqual(Object.keys(shortcuts), ["alt+o"], "only the settings shortcut should be registered");
rows[0].updateResult({ content: [{ type: "text", text: "unique-output-a" }], isError: false });
rows[1].updateResult({ content: [{ type: "text", text: "unique-output-b" }], isError: false });
assert.ok(rows[0].render(160).join("\n").includes("2 次工具调用"));
assert.equal(rows[0].render(160).length, 4, "Pi self-shell adds one blank separator to three content lines");
assert.deepEqual(rows[1].render(160), [], "hidden tools must contribute zero lines, including shell spacing");
await commands.process("answers", ctx);
assert.deepEqual(JSON.parse(readFileSync(preferences, "utf8")), { mode: "answers", lines: 3 });
assert.deepEqual(rows[0].render(160), []);

await commands.process("fold", ctx);
await commands.process("lines 1", ctx);
assert.equal(rows[0].render(160).length, 2);
const beforeToggle = readFileSync(preferences, "utf8");
await commands.process("toggle 1", ctx);
assert.equal(readFileSync(preferences, "utf8"), beforeToggle, "single-group expansion must not alter global preferences");
assert.match(rows[0].render(160).join("\n"), /unique-output-b/);
await commands.process("toggle 1", ctx);
assert.equal(rows[0].render(160).length, 2);
rows[0].setExpanded(true);
// Explicit per-group state wins over the native global expansion switch.
assert.equal(rows[0].render(160).length, 2);
await commands.process("full", ctx);
assert.match(rows[0].render(160).join("\n"), /先查看实现/);
assert.match(rows[0].render(160).join("\n"), /unique-output-a/);
const fullPreferences = readFileSync(preferences, "utf8");
assert.equal(clickHeader(rows[0])?.handled, true);
assert.doesNotMatch(rows[0].render(160).join("\n"), /unique-output-a/, "full mode must allow a temporary per-group collapse");
assert.match(rows[0].render(160).join("\n"), /▸ 过程/);
assert.equal(readFileSync(preferences, "utf8"), fullPreferences);
assert.equal(clickHeader(rows[0])?.handled, true);
assert.match(rows[0].render(160).join("\n"), /unique-output-a/);
const expandedLines = rows[0].render(160);
rows[0].handleMouse({ type: "click", button: "left", x: 0, y: 2, width: 160, height: expandedLines.length });
assert.match(rows[0].render(160).join("\n"), /unique-output-a/, "body clicks must not trigger Pi's anchor-only expansion");
assert.equal(JSON.stringify(branch), original, "display commands must not mutate messages or tool results");
assert.ok(redraws > 0);

// Command and shortcut share the real SettingsList, including immediate saved edits.
let menuKeys = [], menuCheck, menuOpens = 0;
ctx.ui.custom = async (factory) => {
	menuOpens++;
	let closed = false;
	const menu = factory(ui, theme, {}, () => { closed = true; });
	assert.equal(menu.capturesViewportInput, true);
	assert.match(menu.render(160).join("\n"), /过程显示设置（全局自动保存）/);
	for (const width of [40, 80, 160]) assert.ok(menu.render(width).every((line) => visibleWidth(line) <= width));
	menuCheck?.(stripVTControlCharacters(menu.render(160).join("\n")));
	for (const key of menuKeys) menu.handleInput(key);
	assert.ok(closed, "Escape closes settings without reverting applied changes");
};
menuKeys = ["\u001b"];
menuCheck = (text) => assert.match(text, /完整过程/);
const beforeOpen = readFileSync(preferences, "utf8");
const beforeOpenLines = rows[0].render(160);
await shortcuts["alt+o"](ctx);
assert.equal(menuOpens, 1, "Alt+O must open settings, not toggle a group");
assert.equal(readFileSync(preferences, "utf8"), beforeOpen, "open/Escape must not save preferences");
assert.deepEqual(rows[0].render(160), beforeOpenLines);
menuKeys = ["\r", "\r", "\u001b"];
await shortcuts["alt+o"](ctx);
assert.deepEqual(rows[0].render(160), [], "full -> fold -> answers through the menu");
await commands.process("lines 7", ctx);
menuKeys = ["\r", "\u001b[B", "\r", "\u001b"];
menuCheck = (text) => { assert.match(text, /仅看回答/); assert.match(text, /折叠行数\s+7/); };
await shortcuts["alt+o"](ctx);
assert.match(rows[0].render(160).join("\n"), /unique-output-a/, "answers -> full through the menu");
menuKeys = ["\u001b"];
menuCheck = (text) => { assert.match(text, /完整过程/); assert.match(text, /折叠行数\s+8/); };
await commands.process("", ctx);
assert.equal(JSON.stringify(branch), original, "menu must remain display-only");
assert.deepEqual(JSON.parse(readFileSync(preferences, "utf8")), { mode: "full", lines: 8 }, "menu edits must persist both settings");

// Real native thinking component has zero height when hidden with an empty label.
assert.deepEqual(new AssistantMessageComponent(assistant(thought("private thought")), true, undefined, "").render(80), []);
const final = new AssistantMessageComponent(assistant({ type: "text", text: "最终回答" }), true, undefined, "");
assert.match(final.render(80).join("\n"), /最终回答/);

// Restore a different branch; renderer callbacks must resolve the new groups, not stale objects.
branch = [{ type: "message", message: assistant(thought("**新的分支**\n\n- 验证列表\n\n`sample()`\n\n### 深层标题\n\n```python\n# 保留代码注释\nprint('snippet')\n```")) }];
events.session_tree({}, ctx);
assert.deepEqual(rows[0].render(160), []);
const expandedThought = widget(ui, realTheme).render(160).join("\n");
assert.match(expandedThought, /新的分支/);
assert.doesNotMatch(stripVTControlCharacters(expandedThought), /\*\*|`sample\(\)`/, "expanded thinking must render Markdown rather than its markers");
assert.match(expandedThought, /\u001b\[1m/, "strong text must actually be styled bold");
assert.match(expandedThought, /验证列表/);
assert.match(expandedThought, /sample\(\)/);
await commands.process("fold", ctx);
let pureWidget = widget(ui, realTheme);
const foldedThought = stripVTControlCharacters(pureWidget.render(160).join("\n"));
assert.doesNotMatch(foldedThought, /\*\*|`|###/, "collapsed previews must omit completed code fences and heading markers too");
assert.match(foldedThought, /深层标题/);
assert.match(foldedThought, /# 保留代码注释/, "preview cleanup must not strip hashes inside code");
assert.match(foldedThought, /print\('snippet'\)/);
assert.equal(pureWidget.handleMouse({ type: "click", button: "left", x: 0, y: 0, width: 160, height: 2 })?.handled, true);
pureWidget = widget(ui, realTheme);
assert.match(pureWidget.render(160).join("\n"), /▾ 过程/);
assert.match(pureWidget.render(160).join("\n"), /\u001b\[1m/);
menuCheck = (text) => assert.match(text, /折叠过程/);
const pureBeforeOpen = widget(ui, realTheme).render(160);
await shortcuts["alt+o"](ctx);
assert.deepEqual(widget(ui, realTheme).render(160), pureBeforeOpen, "opening settings must preserve tool-less group expansion");
events.message_start({ message: assistant() }, ctx);
events.message_update({ message: assistant(thought("流式思考"), call("live")) }, ctx);
const liveDef = resolver("custom-tool", () => undefined);
const live = new ToolExecutionComponent("custom-tool", "live", {}, { showImages: false }, liveDef, ui, process.cwd());
events.tool_execution_update({ toolCallId: "live", partialResult: { content: [{ type: "text", text: "partial" }] } }, ctx);
assert.match(live.render(160).join("\n"), /partial/);
events.tool_execution_end({ toolCallId: "live", result: { content: [{ type: "text", text: "broken" }] }, isError: true }, ctx);
await commands.process("answers", ctx);
assert.match(live.render(160).join("\n"), /1 个失败/);
menuCheck = (text) => assert.match(text, /仅看回答/);
const opensBeforeAnswers = menuOpens;
await shortcuts["alt+o"](ctx);
assert.equal(menuOpens, opensBeforeAnswers + 1, "settings must open in answers mode too");
// Selecting fold from the shortcut menu clears overrides on older and running groups.
branch = [
	{ type: "message", message: assistant(call("a")) },
	{ type: "message", message: result("a", "older-output") },
	{ type: "message", message: assistant({ type: "text", text: "分隔正文" }, call("live")) },
];
events.session_tree({}, ctx);
rows[0].setExpanded(false);
await commands.process("full", ctx);
await commands.process("toggle 1", ctx);
await commands.process("toggle 1", ctx);
assert.match(rows[0].render(160).join("\n"), /▾ 过程 #1/);
assert.match(live.render(160).join("\n"), /▾ 过程 #2/);
menuKeys = ["\r", "\u001b"];
menuCheck = (text) => assert.match(text, /完整过程/);
await shortcuts["alt+o"](ctx);
assert.match(rows[0].render(160).join("\n"), /▸ 过程 #1/);
assert.match(live.render(160).join("\n"), /▸ 过程 #2/);
assert.deepEqual(JSON.parse(readFileSync(preferences, "utf8")), { mode: "fold", lines: 8 });
branch = [];
events.session_tree({}, ctx);
menuKeys = ["\u001b"];
menuCheck = (text) => assert.match(text, /折叠过程/);
const opensBeforeEmpty = menuOpens;
await shortcuts["alt+o"](ctx);
assert.equal(menuOpens, opensBeforeEmpty + 1, "settings must open without any groups");
const opensBeforeHeadless = menuOpens;
await shortcuts["alt+o"]({ ...ctx, mode: "rpc" });
assert.equal(menuOpens, opensBeforeHeadless, "non-TUI invocations must not open a local menu");
await commands.process("answers", ctx);
events.session_shutdown({}, ctx);
assert.equal(label, undefined);
assert.equal(widget, undefined);
assert.equal(transformer("unchanged"), "unchanged");
const fallback = {};
assert.equal(resolver("read", () => fallback), fallback);
// New extension instances model reloads, session replacement and subsequent Pi launches.
const startFresh = () => {
	const freshEvents = {}, freshCommands = {};
	extension({
		on(name, handler) { freshEvents[name] = handler; },
		registerCommand(name, def) { freshCommands[name] = def.handler; },
		registerShortcut() {}, registerToolRenderer() {}, registerMarkdownTransformer() {},
	});
	freshEvents.session_start({}, ctx);
	return freshCommands.process;
};
assert.deepEqual(JSON.parse(readFileSync(preferences, "utf8")), { mode: "answers", lines: 8 });
let fresh = startFresh();
menuKeys = ["\u001b"];
menuCheck = (text) => { assert.match(text, /仅看回答/); assert.match(text, /折叠行数\s+8/); };
await fresh("", ctx);
assert.equal(notices.length, 0);

// Invalid persisted data produces a visible warning, uses defaults, and is not overwritten on load.
for (const invalid of ["{", "null", '{"mode":"bad","lines":3}', ...[0, -1, 1.5, "3"].map((lines) => JSON.stringify({ mode: "fold", lines }))]) {
	writeFileSync(preferences, invalid);
	notices.length = 0;
	fresh = startFresh();
	assert.equal(notices[0].level, "warning");
	assert.ok(notices[0].message.includes(preferences));
	assert.equal(readFileSync(preferences, "utf8"), invalid);
	await fresh("?", ctx);
	assert.match(notices.at(-1).message, /当前 fold，3 行/);
}

// A failed temporary write leaves the previous complete preferences intact and reports its path.
writeFileSync(preferences, JSON.stringify({ mode: "fold", lines: 3 }));
fresh = startFresh();
const temporary = `${preferences}.${process.pid}.tmp`;
mkdirSync(temporary);
notices.length = 0;
await fresh("answers", ctx);
assert.equal(notices[0].level, "error");
assert.ok(notices[0].message.includes(preferences));
assert.deepEqual(JSON.parse(readFileSync(preferences, "utf8")), { mode: "fold", lines: 3 });
await fresh("?", ctx);
assert.match(notices.at(-1).message, /当前 answers，3 行/, "failed save still applies to the current session");
rmSync(temporary, { recursive: true });

// Alternate --agent-dir profiles have independent defaults/files, including newly created directories.
process.env.PI_CODING_AGENT_DIR = join(agentDir, "second-profile");
fresh = startFresh();
await fresh("lines 6", ctx);
assert.deepEqual(JSON.parse(readFileSync(join(process.env.PI_CODING_AGENT_DIR, "process-fold.json"), "utf8")), { mode: "fold", lines: 6 });
assert.deepEqual(JSON.parse(readFileSync(preferences, "utf8")), { mode: "fold", lines: 3 });
process.env.PI_CODING_AGENT_DIR = agentDir;
console.log("process-fold: projection, renderers, menu, Alt+O settings shortcut, live updates, persistence across instances, profile isolation, invalid data and failed-save checks passed");

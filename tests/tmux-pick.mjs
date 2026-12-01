// Run: node tests/tmux-pick.mjs (requires globally installed Pi and local tmux).
// Only private test servers are created/queried/killed; no model calls or user pane input.
import assert from "node:assert/strict";
import { execFileSync, execFile } from "node:child_process";
import { mkdtemp, realpath, rm, symlink } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { createRequire } from "node:module";
import { promisify } from "node:util";

const root = process.env.PI_PACKAGE_ROOT || join(execFileSync("npm", ["root", "-g"], { encoding: "utf8" }).trim(), "@earendil-works/pi-coding-agent");
const require = createRequire(join(root, "package.json"));
const { createJiti } = require("jiti");
const tuiPath = require.resolve("@earendil-works/pi-tui");
const jiti = createJiti(import.meta.url, { alias: { "@earendil-works/pi-tui": tuiPath } });
const { default: extension, discoverTmux, targetBlock } = await jiti.import(resolve("pi/extensions/tmux-pick.ts"));
const { getKeybindings, visibleWidth } = await jiti.import(tuiPath);
const run = promisify(execFile);
const dir = await realpath(await mkdtemp(join(tmpdir(), "tmux-pick-test-")));
const sockets = [join(dir, "one"), join(dir, "two")];
const tmux = (...args) => execFileSync("tmux", args, { encoding: "utf8" });
let calls = 0;
const exec = async (command, args, options) => {
	assert.equal(command, "tmux");
	assert.deepEqual(args.slice(0, 2), ["-N", "-S"]);
	assert.equal(args[3], "list-panes");
	// Discovery may enumerate conventional sockets; never query user-owned servers in tests.
	if (!sockets.includes(args[2])) return { code: 0, stdout: "", stderr: "", killed: false };
	calls++;
	try {
		const result = await run(command, args, { timeout: options.timeout });
		return { ...result, code: 0, killed: false };
	} catch (error) {
		return { code: error.code, stdout: error.stdout, stderr: error.stderr, killed: error.killed };
	}
};
try {
	for (const socket of sockets) tmux("-S", socket, "-f", "/dev/null", "new-session", "-d", "-s", "same", "-n", "中文 window", "-c", dir);
	const alias = join(dir, "alias");
	await symlink(sockets[0], alias);
	const env = { PI_TMUX_SOCKETS: JSON.stringify([...sockets, alias]), TMUX: `${sockets[0]},123,0` };
	const found = await discoverTmux(exec, "", env);
	assert.deepEqual(found.warnings, []);
	assert.equal(found.targets.length, 2);
	assert.equal(calls, 2, "socket aliases must be deduplicated");
	assert.equal(found.targets[0].pane, found.targets[1].pane, "same pane IDs on different servers remain distinct");
	assert.equal(found.targets[0].windowName, "中文 window");
	assert.match(found.targets[0].serverPid, /^\d+$/);
	assert.match(found.targets[0].panePid, /^\d+$/);
	assert.equal((await discoverTmux(exec, join(dir, "missing"), {})).warnings.length, 1);
	await assert.rejects(discoverTmux(exec, "", { PI_TMUX_SOCKETS: '["relative"]' }), /absolute/);
	await assert.rejects(discoverTmux(exec, "relative", {}), /absolute/);
	const timeout = await discoverTmux(async () => ({ code: 143, stdout: "", stderr: "", killed: true }), sockets[0], {});
	assert.ok(timeout.warnings.some((warning) => warning.includes("killed=true")));
	assert.ok(!targetBlock([{ ...found.targets[0], session: "bad\n\u001b[31m" }]).includes("\u001b"));

	const commands = {};
	const events = {};
	extension({ exec, registerCommand(name, command) { commands[name] = command.handler; }, on(name, handler) { events[name] = handler; } });
	const saved = process.env.PI_TMUX_SOCKETS;
	process.env.PI_TMUX_SOCKETS = JSON.stringify(sockets);
	try {
		let widget;
		let keys = [];
		let expectedChecked = 0;
		const notices = [];
		const ctx = {
			mode: "tui",
			ui: {
				notify: (message, level) => notices.push({ message, level }),
				setWidget: (name, lines) => { assert.equal(name, "tmux-pick"); widget = lines; },
				// Any editor access is a regression: attachments must leave the draft alone.
				getEditorText: () => assert.fail("read editor"),
				setEditorText: () => assert.fail("changed editor"),
				custom: async (factory) => {
					let result;
					const component = factory({ terminal: { rows: 24 }, requestRender() {} }, { fg: (_, text) => text }, getKeybindings(), (value) => { result = value; });
					assert.equal(component.render(160).filter((line) => line.includes("[x]")).length, expectedChecked);
					for (const width of [20, 80, 160]) {
						assert.ok(component.render(width).every((line) => visibleWidth(line) <= width));
					}
					for (const key of keys) component.handleInput(key);
					return result;
				},
			},
		};
		const pick = async (inputKeys, checked = 0) => {
			keys = inputKeys;
			expectedChecked = checked;
			await commands["tmux-pick"]("", ctx);
			assert.ok(!notices.some((notice) => notice.level === "error"), JSON.stringify(notices));
		};
		const submit = (text, source = "interactive", images) => events.input({ text, source, images }, ctx);
		await pick([" ", "\u001b[B", " ", "\r"]);
		assert.equal(widget.length, 3);
		await pick(["\u001b"], 2); // Cancel preserves the two pending targets.
		assert.equal(widget.length, 3);
		for (const text of ["!pwd", "!!pwd", "/reload", "/tmux-clear", "   "]) {
			assert.equal(submit(text), undefined);
			assert.equal(widget.length, 3);
		}
		assert.equal(submit("background", "extension"), undefined);
		assert.equal(submit("RPC", "rpc"), undefined);
		const images = [{ type: "image", data: "test", mimeType: "image/png" }];
		const result = submit("终端 1 跑测试", "interactive", images);
		assert.equal(result.action, "transform");
		assert.ok(result.text.startsWith("终端 1 跑测试\n\nTmux targets selected locally"));
		assert.ok(sockets.every((socket) => result.text.includes(socket)));
		assert.equal(result.images, images);
		assert.equal(widget, undefined);
		assert.equal(submit("下一个问题"), undefined);
		await pick([" ", "\r"]);
		await pick([" ", "\u001b[B", " ", "\r"], 1); // Replace, not append.
		assert.equal(widget.length, 2);
		assert.ok(widget[1].includes(sockets[1]));
		assert.equal(submit("/skill:tmux 查看错误").action, "transform");
		await pick([" ", "\r"]);
		await commands["tmux-clear"]("", ctx);
		assert.equal(widget, undefined);
		await pick([" ", "\r"]);
		await pick([" ", "\r"], 1); // Empty confirmation clears.
		assert.equal(widget, undefined);
		await pick([" ", "\r"]);
		events.session_start({}, ctx);
		assert.equal(widget, undefined);
		assert.equal(submit("新会话"), undefined);
	} finally {
		if (saved === undefined) delete process.env.PI_TMUX_SOCKETS;
		else process.env.PI_TMUX_SOCKETS = saved;
	}
	console.log("PASS: discovery, aliases, cross-server pane IDs, diagnostics, multi-select, widget attachments, reselection, cancellation, input injection, local-command exclusion, one-shot clearing, session reset, narrow/CJK rendering; no model API used");
} finally {
	for (const socket of sockets) {
		try { tmux("-S", socket, "kill-server"); } catch { /* Server may not have started. */ }
	}
	await rm(dir, { recursive: true, force: true });
}

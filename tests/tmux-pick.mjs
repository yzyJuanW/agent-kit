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

	let handler;
	extension({ exec, registerCommand(name, command) { assert.equal(name, "tmux-pick"); handler = command.handler; } });
	const saved = process.env.PI_TMUX_SOCKETS;
	process.env.PI_TMUX_SOCKETS = JSON.stringify(sockets);
	try {
		for (const action of ["select", "cancel", "empty", "toggle-off"]) {
			let draft = "已有任务";
			const notices = [];
			await handler("", {
				mode: "tui",
				ui: {
					notify: (message, level) => notices.push({ message, level }),
					getEditorText: () => draft,
					setEditorText: (text) => { draft = text; },
					custom: async (factory) => {
						let result;
						const component = factory({ terminal: { rows: 24 }, requestRender() {} }, { fg: (_, text) => text }, getKeybindings(), (value) => { result = value; });
						for (const width of [20, 80, 160]) {
							assert.ok(component.render(width).every((line) => visibleWidth(line) <= width));
						}
						if (action === "select" || action === "toggle-off") {
							component.handleInput(" ");
							assert.ok(component.render(100).some((line) => line.includes("[x]")));
							if (action === "select") component.handleInput("\u001b[B");
							component.handleInput(" ");
						}
						component.handleInput(action === "cancel" ? "\u001b" : "\r");
						return result;
					},
				},
			});
			assert.ok(!notices.some((notice) => notice.level === "error"), JSON.stringify(notices));
			if (action === "select") {
				assert.ok(draft.startsWith("已有任务\n\nTmux targets selected locally"));
				assert.ok(sockets.every((socket) => draft.includes(socket)));
			} else assert.equal(draft, "已有任务");
		}
	} finally {
		if (saved === undefined) delete process.env.PI_TMUX_SOCKETS;
		else process.env.PI_TMUX_SOCKETS = saved;
	}
	console.log("PASS: discovery, aliases, cross-server pane IDs, diagnostics, multi-select, cancellation, draft preservation, narrow/CJK rendering; no model API used");
} finally {
	for (const socket of sockets) {
		try { tmux("-S", socket, "kill-server"); } catch { /* Server may not have started. */ }
	}
	await rm(dir, { recursive: true, force: true });
}

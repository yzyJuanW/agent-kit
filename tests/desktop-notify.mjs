// Run with Node.js supporting TypeScript stripping. No real desktop notifications.
import assert from "node:assert/strict";
import extension from "../pi/extensions/desktop-notify.ts";

const platform = Object.getOwnPropertyDescriptor(process, "platform");
const realNow = Date.now;
let now = 0;
const events = {}, commands = {}, calls = [], warnings = [];
let result = { code: 0, killed: false, stderr: "" };
let failure;
const ctx = {
  mode: "tui", cwd: '/work/项目 "quoted" $(touch nope)',
  ui: { notify: (text, level) => warnings.push({ text, level }) },
};
const setPlatform = value => Object.defineProperty(process, "platform", { value, configurable: true });
try {
  Date.now = () => now;
  extension({
    on: (name, handler) => { events[name] = handler; },
    registerCommand: (name, command) => { commands[name] = command.handler; },
    exec: async (...args) => { calls.push(args); if (failure) throw failure; return result; },
  });
  const start = () => events.agent_start({}, ctx);
  const settle = (aborted = false) => events.agent_settled({ aborted }, ctx);
  setPlatform("linux");
  await settle();
  start(); now = 10_000; await settle();
  assert.equal(calls.length, 0, "no start or short runs do not notify");
  start(); now += 6_000; start(); now += 5_000; await settle();
  assert.equal(calls.length, 1, "retries share the first start time");
  assert.deepEqual(calls[0], ["notify-send", ["--app-name=Pi", "--hint=byte:suppress-sound:1", "--", 'Pi · 项目 "quoted" $(touch nope)', "本轮已结束，请查看结果。"], { timeout: 5000 }]);
  await settle();
  start(); now += 20_000; await settle(true);
  start(); now += 20_000; events.session_shutdown(); await settle();
  assert.equal(calls.length, 1, "duplicate, aborted and shutdown runs stay silent");
  for (const mode of ["rpc", "print", "json"]) {
    ctx.mode = mode; start(); now += 20_000; await settle();
    await commands["notify-test"]("", ctx);
  }
  assert.equal(calls.length, 1, "non-TUI modes stay silent");
  ctx.mode = "tui";
  setPlatform("darwin");
  await commands["notify-test"]("", ctx);
  const [command, args] = calls.at(-1);
  assert.equal(command, "osascript");
  assert.match(args[1], /display notification \(item 2 of argv\) with title \(item 1 of argv\)/);
  assert.equal(args[1].includes(ctx.cwd), false, "project name is not executable script");
  assert.equal(args[1].includes("sound name"), false);
  assert.equal(args[2], "--");
  assert.equal(args[3], 'Pi · 项目 "quoted" $(touch nope)');
  assert.match(args[4], /测试/);
  start(); now += 10_001; await settle();
  assert.equal(calls.length, 3, "macOS automatic notification");
  result = { code: 1, killed: false, stderr: "No desktop bus" };
  await commands["notify-test"]("", ctx);
  assert.match(warnings.at(-1).text, /osascript exited 1: No desktop bus/);
  failure = new Error("spawn notify-send ENOENT");
  setPlatform("linux");
  await commands["notify-test"]("", ctx);
  assert.match(warnings.at(-1).text, /ENOENT/);
  assert.equal(warnings.at(-1).level, "warning");
  setPlatform("win32");
  const count = calls.length;
  await commands["notify-test"]("", ctx);
  assert.equal(calls.length, count);
  assert.match(warnings.at(-1).text, /macOS and Linux only/);
  setPlatform("linux");
  failure = undefined;
  result = { code: 0, killed: false, stderr: "" };
  const message = (role, content) => events.message_end({ message: { role, content } }, ctx);
  message("user", "修复通知插件");
  start();
  message("assistant", [{ type: "text", text: "完成。\n> RECAP: 已**修复** [通知](https://example.com)。\n> 测试通过。" }]);
  now += 11_000; await settle();
  assert.equal(calls.at(-1)[1].at(-1), "已修复 通知。 测试通过。");
  message("user", "检查安装配置"); start();
  message("assistant", [{ type: "text", text: "没有摘要。" }]);
  now += 11_000; await settle();
  assert.equal(calls.at(-1)[1].at(-1), "本轮已结束：检查安装配置");
  message("user", "长".repeat(200)); start();
  now += 11_000; await settle();
  assert.equal(Array.from(calls.at(-1)[1].at(-1)).length, 160);
  assert.ok(calls.at(-1)[1].at(-1).endsWith("…"));
  start(); now += 11_000; await settle();
  assert.equal(calls.at(-1)[1].at(-1), "本轮已结束，请查看结果。", "previous summaries are cleared");
  console.log("desktop-notify checks passed");
} finally {
  Date.now = realNow;
  Object.defineProperty(process, "platform", platform);
}

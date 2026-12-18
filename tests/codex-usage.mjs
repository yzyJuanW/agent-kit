// Run: node tests/codex-usage.mjs (Node with TypeScript stripping support).
// No credentials or network: exercise commands, timers, and stale responses.
import assert from "node:assert/strict";
import { setImmediate as tick } from "node:timers/promises";
import extension from "../pi/extensions/codex-usage.ts";

const saved = { fetch, setInterval, clearInterval };
const commands = {};
const events = {};
const requests = [];
let interval;
let status;
const notices = [];
const ctx = {
  model: { provider: "openai-codex" },
  modelRegistry: { getApiKeyForProvider: async () => "header.e30.signature" },
  ui: {
    setStatus(key, value) { assert.equal(key, "codex-usage"); status = value; },
    notify(message, level) { notices.push({ message, level }); },
  },
};
const reply = (index, used = 20, ok = true) => requests[index]({
  ok, status: ok ? 200 : 503,
  json: async () => ({ rate_limit: { primary_window: { limit_window_seconds: 18000, used_percent: used } } }),
});
try {
  globalThis.fetch = () => new Promise(resolve => requests.push(resolve));
  globalThis.setInterval = (fn, delay) => { assert.equal(delay, 300000); interval = fn; return 1; };
  globalThis.clearInterval = () => { interval = undefined; };
  extension({
    registerCommand(name, command) { commands[name] = command.handler; },
    on(name, handler) { events[name] = handler; },
  });
  const hide = () => commands["codex-usage-hide"]("", ctx);
  const refresh = () => commands["codex-usage-refresh"]("", ctx);
  await events.session_start({}, ctx);
  await tick();
  assert.equal(requests.length, 1);
  await hide();
  reply(0);
  await tick();
  assert.equal(status, undefined, "in-flight result cannot undo hide");
  interval();
  await events.agent_settled({ aborted: false }, ctx);
  await events.model_select({}, ctx);
  await tick();
  assert.equal(requests.length, 1, "hidden mode skips automatic queries");

  const manual = refresh();
  await tick();
  reply(1);
  await manual;
  assert.match(status, /5h 80%/);
  interval();
  await tick();
  assert.equal(requests.length, 3, "manual refresh restores automatic queries");
  const newer = refresh();
  await tick();
  reply(2, 90);
  await tick();
  interval();
  await tick();
  assert.equal(requests.length, 4, "older request cannot release newer busy guard");
  reply(3, 30);
  await newer;
  assert.match(status, /5h 70%/);

  const pending = refresh();
  await tick();
  await hide();
  const restored = refresh();
  await tick();
  reply(5, 40);
  await restored;
  reply(4, 99);
  await pending;
  assert.match(status, /5h 60%/, "stale response cannot overwrite restored display");

  const failed = refresh();
  await tick();
  reply(6, 0, false);
  await failed;
  assert.equal(status, "Codex usage unavailable");
  ctx.model = { provider: "anthropic" };
  await events.model_select({}, ctx);
  await refresh();
  await events.agent_settled({ aborted: false }, ctx);
  await tick();
  assert.equal(status, undefined);
  assert.equal(notices.at(-1).level, "warning");
  assert.equal(requests.length, 7);

  ctx.model = { provider: "openai-codex" };
  await events.agent_settled({ aborted: true }, ctx);
  await tick();
  assert.equal(requests.length, 7, "aborted runs skip refresh");
  interval();
  await tick();
  await events.agent_settled({ aborted: false }, ctx);
  await tick();
  assert.equal(requests.length, 9, "completed reply supersedes a pending timer query");
  reply(8, 45);
  await tick();
  reply(7, 40);
  await tick();
  assert.match(status, /5h 55%/);

  const shutdownPending = refresh();
  await tick();
  await events.session_shutdown({}, ctx);
  const beforeShutdownReply = status;
  reply(9);
  await shutdownPending;
  assert.equal(status, beforeShutdownReply);
  assert.equal(interval, undefined);
  console.log("codex-usage checks passed");
} finally {
  Object.assign(globalThis, saved);
}

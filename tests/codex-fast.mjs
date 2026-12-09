// Offline regression check: node tests/codex-fast.mjs (Node with TypeScript stripping support)
import assert from "node:assert/strict";
import codexFast from "../pi/extensions/codex-fast.ts";

const handlers = new Map();
const commands = new Map();
const statuses = new Map();
const notices = [];
codexFast({
  on: (name, handler) => handlers.set(name, handler),
  registerCommand: (name, command) => commands.set(name, command),
});
const ctx = {
  hasUI: true,
  model: { provider: "openai-codex", api: "openai-codex-responses", id: "test-model" },
  ui: {
    setStatus: (key, value) => statuses.set(key, value),
    notify: (...args) => notices.push(args),
  },
};
const emit = (name, event = {}) => handlers.get(name)(event, ctx);
const fast = (arg) => commands.get("fast").handler(arg, ctx);
const payload = { model: "test-model", reasoning: { effort: "high" }, input: [], service_tier: "default" };
const snapshot = structuredClone(payload);
const request = () => emit("before_provider_request", { payload });

emit("session_start");
assert.equal(request(), undefined);
assert.equal(statuses.get("codex-fast"), "Fast: off");
await fast("on");
assert.deepEqual(request(), { ...payload, service_tier: "priority" });
assert.deepEqual(payload, snapshot, "must not mutate the original payload");
assert.equal(statuses.get("codex-fast"), "Fast: requested");
await fast("status");
assert.equal(request().service_tier, "priority");
await fast("invalid");
assert.equal(notices.at(-1)[1], "warning");
assert.equal(request().service_tier, "priority");
ctx.model.provider = "openai";
emit("model_select");
assert.equal(request(), undefined);
assert.match(statuses.get("codex-fast"), /standby/);
ctx.model.provider = "openai-codex";
ctx.model.api = "openai-responses";
assert.equal(request(), undefined);
ctx.model.api = "openai-codex-responses";
assert.equal(emit("before_provider_request", { payload: { model: "background-model" } }), undefined);
assert.equal(emit("before_provider_request", { payload: null }), undefined);
await fast("off");
assert.equal(request(), undefined);
await fast("on");
emit("session_start");
assert.equal(request(), undefined, "new/reloaded sessions must default to off");
ctx.hasUI = false;
await fast("on");
assert.equal(request().service_tier, "priority");
console.log("PASS: default-off, commands, Codex isolation, payload preservation, session reset, headless mode");

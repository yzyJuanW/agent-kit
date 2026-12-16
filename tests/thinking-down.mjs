// Offline check using installed Pi APIs: node tests/thinking-down.mjs.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = process.env.PI_PACKAGE_ROOT || join(execFileSync("npm", ["root", "-g"], { encoding: "utf8" }).trim(), "@earendil-works/pi-coding-agent");
const require = createRequire(join(root, "package.json"));
const { createJiti } = require("jiti");
// Match Pi's extension-loader alias; pi-ai exposes import-only package exports.
const compat = join(root, "dist/core/extensions/pi-ai-extension-view.js");
const jiti = createJiti(import.meta.url, { alias: { "@earendil-works/pi-ai/compat": compat } });
const { default: extension } = await jiti.import(fileURLToPath(new URL("../pi/extensions/thinking-down.ts", import.meta.url)));
const { getSupportedThinkingLevels } = await import(pathToFileURL(compat).href);
const { KeybindingsManager } = await import(pathToFileURL(join(root, "dist/core/keybindings.js")).href);
const config = JSON.parse(readFileSync(new URL("../pi/keybindings.json", import.meta.url), "utf8"));
const bindings = new KeybindingsManager(config);
assert.equal(bindings.matches("\x1b=", "app.thinking.cycle"), true);
assert.equal(bindings.matches("\x1b[Z", "app.thinking.cycle"), false);
assert.deepEqual(config["app.editor.external"], []);
assert.deepEqual(config["tui.altScreen.searchNext"], []);
assert.equal(config["app.message.dequeue"], "alt+q");

let shortcut;
let level = "high";
let changes = 0;
const notices = [];
extension({
  registerShortcut(key, options) {
    assert.equal(key, "alt+-");
    shortcut = options.handler;
  },
  getThinkingLevel: () => level,
  setThinkingLevel(value) { level = value; changes++; },
});
const ctx = { ui: { notify: (...args) => notices.push(args) } };
// Cover ordinary levels and model-specific maps, including xhigh/max support.
for (const model of [
  { reasoning: true },
  { reasoning: true, thinkingLevelMap: { off: null, minimal: null, xhigh: "xhigh" } },
  { reasoning: true, thinkingLevelMap: { minimal: null, max: "max" } },
]) {
  ctx.model = model;
  const levels = getSupportedThinkingLevels(model);
  for (let i = 0; i < levels.length; i++) {
    level = levels[i];
    await shortcut(ctx);
    assert.equal(level, levels[(i + levels.length - 1) % levels.length]);
    assert.deepEqual(notices.at(-1), [`Thinking: ${level}`, "info"]);
  }
}
const before = changes;
for (const model of [undefined, { reasoning: false }]) {
  ctx.model = model;
  await shortcut(ctx);
  assert.equal(changes, before, "missing/non-reasoning models must not change effort");
  assert.deepEqual(notices.at(-1), ["当前模型不支持调整思考强度", "info"]);
}
console.log("PASS: keybindings, Shift+Tab removal, reverse cycling, model-specific levels, non-reasoning models");

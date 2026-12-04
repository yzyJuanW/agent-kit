// Run: node tests/network-check.mjs (Node with TypeScript stripping support).
// Mock network/UI for decisions; a local server verifies real HEAD and timeout.
import assert from "node:assert/strict";
import { createServer } from "node:http";
import extension from "../pi/extensions/network-check.ts";

const originalFetch = globalThis.fetch;
const handlers = {};
const requests = [];
const dialogs = [];
const notices = [];
let choices = [];
let editor = "";
let status;
const ctx = {
  mode: "tui",
  model: { provider: "openai-codex", baseUrl: "https://example.test/backend-api?secret=hidden" },
  ui: {
    setStatus(key, value) { assert.equal(key, "network-check"); status = value; },
    async select(title, options) { dialogs.push(title); return options[choices.shift()]; },
    getEditorText() { return editor; },
    setEditorText(text) { editor = text; },
    notify(text) { notices.push(text); },
  },
};
extension({ on(name, handler) { handlers[name] = handler; } });
const input = (overrides = {}) => handlers.input({ text: "hello", source: "interactive", ...overrides }, ctx);
const failed = () => { throw new TypeError("secret URL", { cause: { code: "ECONNREFUSED" } }); };
try {
  for (const provider of ["openai-codex", "anthropic", "local"]) {
    ctx.model.provider = provider;
    for (const statusCode of [200, 302, 401, 403, 404, 405, 429, 503]) {
      globalThis.fetch = async (url, options) => {
        requests.push(url.href);
        assert.equal(url.href, "https://example.test/backend-api");
        assert.equal(options.method, "HEAD");
        assert.equal(options.redirect, "manual");
        assert.equal(options.headers, undefined);
        assert.equal(options.body, undefined);
        return new Response(null, { status: statusCode });
      };
      assert.equal((await input()).action, "continue");
      assert.equal(status, undefined);
    }
  }
  assert.equal(dialogs.length, 0);
  assert.equal(requests.length, 24, "no caching between prompts");

  globalThis.fetch = failed;
  choices = [2];
  assert.equal((await input()).action, "handled");
  assert.equal(editor, "hello");
  assert.match(dialogs.at(-1), /ECONNREFUSED/);
  assert.doesNotMatch(dialogs.at(-1), /secret/);

  choices = [1];
  assert.equal((await input({ text: "/skill:test", streamingBehavior: "followUp" })).action, "continue");
  choices = [undefined]; // Escape cancels; preserve an unrelated newer draft.
  editor = "new draft";
  assert.equal((await input()).action, "handled");
  assert.equal(editor, "hello\nnew draft");

  let attempts = 0;
  choices = [0];
  globalThis.fetch = async () => { if (++attempts === 1) failed(); return new Response(); };
  assert.equal((await input()).action, "continue");
  assert.equal(attempts, 2);

  const image = { type: "image", data: "AA==", mimeType: "image/png" };
  globalThis.fetch = failed;
  choices = [2];
  await input({ images: [image] });
  globalThis.fetch = async () => new Response();
  assert.deepEqual(await input({ text: "edited" }), { action: "transform", text: "edited", images: [image] });
  assert.equal((await input()).action, "continue", "images consumed once");
  globalThis.fetch = failed;
  choices = [2];
  await input({ images: [image] });
  handlers.session_shutdown();
  globalThis.fetch = async () => new Response();
  assert.equal((await input()).action, "continue", "no attachments leak into another session");

  globalThis.fetch = () => { assert.fail("non-interactive input must not probe"); };
  assert.equal((await input({ source: "extension" })).action, "continue");
  assert.equal((await input({ source: "rpc" })).action, "continue");
  ctx.mode = "print";
  assert.equal((await input()).action, "continue");
  ctx.mode = "tui";

  globalThis.fetch = originalFetch;
  let hang = false;
  const server = createServer((req, res) => {
    assert.equal(req.method, "HEAD");
    assert.equal(req.headers.authorization, undefined);
    if (!hang) res.writeHead(405).end();
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  try {
    ctx.model.baseUrl = `http://127.0.0.1:${server.address().port}/api`;
    assert.equal((await input()).action, "continue");
    hang = true;
    choices = [2];
    const start = Date.now();
    assert.equal((await input()).action, "handled");
    assert.match(dialogs.at(-1), /超时（5 秒）/);
    assert.ok(Date.now() - start >= 4900);
    assert.ok(Date.now() - start < 7000);
    assert.equal(status, undefined);
  } finally {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
  console.log("network-check checks passed");
} finally {
  globalThis.fetch = originalFetch;
}

import assert from 'node:assert/strict';
import test from 'node:test';
import { once } from 'node:events';
import { mkdirSync } from 'node:fs';
import { createServer } from 'node:net';
import { createInterface } from 'node:readline';
import report from '../pi/extensions/pi-ade.ts';

// Standalone: node --test tests/pi-ade.mjs (Pi reporter).
// Shipping receiver: PI_ADE_VSCODE_ROOT=/absolute/path/to/vscode-kit node --test tests/pi-ade/communication.mjs
const id = '0182a987-58b6-73d2-a194-f8d31512cdef';

test('Pi publishes only snapshot fields and refreshes the name without changing phase', { timeout: 6000 }, async t => {
  const dir = `/tmp/pi-ade-${process.getuid()}`;
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const server = createServer().listen(`${dir}/${process.pid}.sock`);
  t.after(() => server.close());
  const connected = once(server, 'connection');
  const events = new Map();
  let name;
  report({
    on: (event, handler) => events.set(event, handler),
    getActiveTools: () => ['read'],
    getSessionName: () => name,
  });
  const previous = process.env.TERM_PROGRAM;
  process.env.TERM_PROGRAM = 'vscode';
  t.after(() => {
    events.get('session_shutdown')();
    if (previous === undefined) delete process.env.TERM_PROGRAM;
    else process.env.TERM_PROGRAM = previous;
  });
  events.get('session_start')({}, {
    cwd: '/work', mode: 'tui', isIdle: () => true, sessionManager: { getSessionId: () => id },
  });
  const [socket] = await connected;
  t.after(() => socket.destroy());
  const lines = createInterface({ input: socket })[Symbol.asyncIterator]();
  const next = async () => JSON.parse((await lines.next()).value);
  const first = await next();
  assert.deepEqual(first, { pid: process.pid, id, cwd: '/work', phase: 'idle', since: first.since, mode: 'pi' });
  name = '重命名';
  events.get('session_info_changed')({ name });
  assert.deepEqual(await next(), { ...first, name });
  for (name of [undefined, ' ', 'bad\nname', '名'.repeat(2800)]) {
    events.get('session_info_changed')({ name });
    assert.deepEqual(await next(), first);
  }
});

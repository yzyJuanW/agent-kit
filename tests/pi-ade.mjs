import assert from 'node:assert/strict';
import test from 'node:test';
import { once } from 'node:events';
import { mkdirSync } from 'node:fs';
import { createServer } from 'node:net';
import { createInterface } from 'node:readline';
import report from '../pi/extensions/pi-ade.ts';
import { Sessions } from '../vscode/pi-ade/sessions.js';

// Standalone: node --test tests/pi-ade.mjs (legacy session regressions + outbound wire).
// Shipping receiver: PI_ADE_VSCODE_ROOT=/absolute/path/to/vscode-kit node --test tests/pi-ade/communication.mjs
const id = '0182a987-58b6-73d2-a194-f8d31512cdef';

test('settled stays unread until explicitly opened, waiting cannot be dismissed', () => {
  const sessions = new Sessions();
  const terminal = {};
  const update = phase => sessions.update(terminal, { pid: 1234, id, cwd: '/work/foo', phase, since: 100 });
  const current = () => sessions.list()[0];
  update('working');
  assert.equal(current().phase, 'working');
  update('waiting');
  sessions.read(terminal);
  assert.equal(current().phase, 'waiting');
  update('working');
  update('ended');
  assert.equal(current().phase, 'ended');
  sessions.read(terminal, 200);
  assert.equal(current().phase, 'idle');
  assert.equal(current().since, 200);
  sessions.disconnect(terminal);
  update('ended');
  assert.equal(current().phase, 'idle');
  sessions.remove(terminal);
  update('ended');
  assert.equal(current().phase, 'ended');
});

test('local labels follow updates but not a replacement or closed session', () => {
  const sessions = new Sessions();
  const t = {};
  const update = id => sessions.update(t, { pid: 1234, id, cwd: '/work/foo', phase: 'idle', since: 100 });
  update(id);
  assert.equal(sessions.list()[0].label, 'foo · 12cdef');
  sessions.rename(t, 'review');
  update(id);
  assert.equal(sessions.list()[0].label, 'review');
  sessions.disconnect(t);
  assert.equal(sessions.list().length, 0);
  update(id);
  assert.equal(sessions.list()[0].label, 'review');
  update(id.slice(0, -6) + '654321');
  assert.equal(sessions.list()[0].label, 'foo · 654321');
  sessions.remove(t);
  assert.deepEqual(sessions.list(), []);
});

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

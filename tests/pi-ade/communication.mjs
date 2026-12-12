import assert from 'node:assert/strict';
import test from 'node:test';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createConnection } from 'node:net';
import { setTimeout as delay } from 'node:timers/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import report from '../../pi/extensions/pi-ade.ts';

// Exercise the shipping receiver, not the frozen copy in agent-kit.
// Set PI_ADE_VSCODE_ROOT to the matching vscode-kit checkout for worktrees.
const root = process.env.PI_ADE_VSCODE_ROOT ?? resolve(import.meta.dirname, '../../../vscode-kit');
const receiver = createRequire(resolve(root, 'extensions/pi-ade/terminal.js'));
const { listen } = receiver('./terminal.js');
const { Sessions } = receiver('./sessions.js');

const id = '0182a987-58b6-73d2-a194-f8d31512cdef';

test('same session loses absent metadata on unnamed and legacy snapshots', () => {
  const sessions = new Sessions();
  const terminal = {};
  const frame = { pid: 1234, id, cwd: '/work', phase: 'idle', since: 10 };
  const update = extra => {
    sessions.update(terminal, { ...frame, ...extra });
    const { name, mode } = sessions.list()[0];
    return [name, mode];
  };
  const named = { mode: 'picode', name: '任务' };
  assert.deepEqual(update(named), ['任务', 'picode']);
  assert.deepEqual(update({ mode: 'pi' }), [undefined, 'pi']);
  update(named);
  sessions.disconnect(terminal);
  assert.deepEqual(update({}), [undefined, undefined]);
});

async function until(check) {
  for (let i = 0; i < 150; i++) {
    if (check()) return;
    await delay(30);
  }
  assert.fail('timeout: ' + check);
}

test('manual Pi discovers its terminal only, disconnects and replays on host restart', async t => {
  const events = new Map();
  report({
    getSessionName: () => '审阅',
    getActiveTools: () => ['codemode'],
    on: (name, handler) => events.set(name, handler),
  });
  const emit = name => events.get(name)({ title: 'private' }, {
    cwd: '/work/foo', mode: 'tui', isIdle: () => true, sessionManager: { getSessionId: () => id },
  });
  const previous = process.env.TERM_PROGRAM;
  process.env.TERM_PROGRAM = 'vscode';
  t.after(() => {
    emit('session_shutdown');
    if (previous === undefined) delete process.env.TERM_PROGRAM;
    else process.env.TERM_PROGRAM = previous;
  });
  emit('session_start');
  emit('agent_start');
  const wrong = [], errors = [];
  const other = listen(90000000 + process.pid, state => wrong.push(state), e => errors.push(e));
  t.after(() => other.dispose());
  let current;
  const open = () => listen(process.pid, state => current = state, e => errors.push(e));
  let host = open();
  t.after(() => host.dispose());
  await until(() => current?.phase === 'working');
  assert.deepEqual(Object.keys(current).sort(), ['cwd', 'id', 'mode', 'name', 'phase', 'pid', 'since']);
  assert.equal(current.mode, 'picode');
  assert.equal(current.name, '审阅');
  assert.equal(current.cwd, '/work/foo');
  emit('ui_prompt_start');
  await until(() => current?.phase === 'waiting');
  emit('ui_prompt_end');
  await until(() => current?.phase === 'working');
  host.dispose();
  await until(() => !current);
  emit('agent_settled');
  host = open();
  await until(() => current?.phase === 'ended');
  assert.equal(current.mode, 'picode');
  assert.equal(current.name, '审阅');
  const finished = current.since;
  emit('ui_prompt_start');
  await until(() => current?.phase === 'waiting');
  emit('ui_prompt_end');
  await until(() => current?.phase === 'ended');
  assert.equal(current.since, finished, 'a standalone dialog is not a new completed turn');
  emit('session_shutdown');
  await until(() => !current);
  assert.deepEqual(wrong, []);
  assert.deepEqual(errors, []);
});

test('invalid or oversized frames never replace a live session; newer connection wins', async t => {
  const errors = [];
  let current;
  const host = listen(process.pid, state => current = state, e => errors.push(e));
  t.after(() => host.dispose());
  const connect = () => createConnection(`/tmp/pi-ade-${process.getuid()}/${process.pid}.sock`);
  const frame = { pid: process.pid, id, cwd: '/work', phase: 'idle', since: 10 };
  const old = connect();
  old.write(JSON.stringify(frame) + '\n');
  await until(() => current?.phase === 'idle');
  for (const line of [
    JSON.stringify({ ...frame, pid: process.ppid }) + '\n',
    JSON.stringify({ ...frame, title: 'private' }) + '\n',
    JSON.stringify({ ...frame, mode: 'other' }) + '\n',
    JSON.stringify({ ...frame, name: 123 }) + '\n',
    JSON.stringify({ ...frame, name: 'bad\nname' }) + '\n',
    JSON.stringify({ ...frame, name: '   ' }) + '\n',
    JSON.stringify({ ...frame, name: '名'.repeat(2800) }) + '\n',
    '{}\n', 'x'.repeat(9000), 'bad\n',
  ]) {
    const bad = connect();
    bad.write(line);
    await until(() => bad.destroyed);
    assert.deepEqual(current, frame);
  }
  assert.equal(errors.length, 10);
  assert.ok(errors.every(e => !e.message.includes('private')));
  const fresh = connect();
  const named = { ...frame, phase: 'working', mode: 'picode', name: '审阅 <A> & B' };
  fresh.write(JSON.stringify(named) + '\n');
  await until(() => old.destroyed);
  assert.deepEqual(current, named);
  fresh.destroy();
  await until(() => !current);
});

test('a killed extension host leaves a reusable endpoint', async t => {
  const path = `/tmp/pi-ade-${process.getuid()}/${process.pid}.sock`;
  // Create and validate the private directory even when running this test alone.
  listen(process.pid, assert.fail, assert.fail).dispose();
  const child = spawn(process.execPath, ['-e',
    "require('net').createServer().listen(process.argv[1], () => console.log('ready'))", path]);
  t.after(() => child.kill());
  await once(child.stdout, 'data');
  child.kill('SIGKILL');
  await once(child, 'exit');
  const errors = [];
  let state;
  const host = listen(process.pid, s => state = s, e => errors.push(e));
  t.after(() => host.dispose());
  await delay(100);
  assert.deepEqual(errors, []);
  const socket = createConnection(path);
  socket.write(JSON.stringify({ pid: process.pid, id, cwd: '/work', phase: 'idle', since: 10 }) + '\n');
  await until(() => state);
  socket.destroy();
});

test('Pi running below an existing shell is discovered and removed on SIGKILL', async t => {
  let current;
  const host = listen(process.pid, state => current = state, assert.fail);
  t.after(() => host.dispose());
  const child = spawn(process.execPath, ['--input-type=module', '-e', `
    import report from './pi/extensions/pi-ade.ts';
    report({ getSessionName: () => undefined, getActiveTools: () => ['read'], on(name, handler) {
      if (name === 'session_start') handler({}, {
        mode: 'tui', cwd: '/work', isIdle: () => true, sessionManager: { getSessionId: () => '${id}' },
      });
    } });
    setInterval(() => {}, 1000);
  `], { env: { ...process.env, TERM_PROGRAM: 'vscode' } });
  t.after(() => child.kill());
  await until(() => current?.pid === child.pid);
  assert.equal(current.mode, 'pi');
  assert.ok(!('name' in current));
  child.kill('SIGKILL');
  await until(() => !current);
});

const assert = require('node:assert/strict');
const { existsSync, statSync, writeFileSync } = require('node:fs');
const { setTimeout: delay } = require('node:timers/promises');
const vscode = require('vscode');

async function until(check) {
  for (let i = 0; i < 100; i++) {
    if (check()) return;
    await delay(50);
  }
  assert.fail('timeout: ' + check);
}

// Exercise presentation with the real VS Code classes, without a Pi process.
function checkPresentation() {
  const { row, summary } = require('../vscode/pi-ade/presentation');
  const item = {
    label: '```\n[run](command:piAde.new)', cwd: '/work/\r\n```\nhttps://example.org',
    id: '12345678-1234-1234-1234-123456789abc', pid: 1234, since: Date.now() - 3900000,
  };
  const rows = ['waiting', 'ended', 'working', 'idle'].map(phase => ({ ...item, phase }));
  const entries = rows.map(row);
  assert.deepEqual(entries.map(e => e.iconPath.id), ['bell-dot', 'mail', 'pulse', 'circle-outline']);
  assert.equal(new Set(entries.map(e => e.iconPath.color.id)).size, 4);
  const entry = entries[0];
  assert.equal(entry.description, '等待交互 · 1h5m');
  assert.ok(!entry.tooltip.isTrusted);
  for (const { tooltip } of [entry, row({ ...rows[0], label: '```' })]) {
    assert.equal(tooltip.value.split('\n').filter(line => line.startsWith('```')).length, 2);
    assert.ok(tooltip.value.includes('名称  ```'));
  }
  for (const field of ['[run](command:piAde.new)', '/work/', item.id, '1234']) {
    assert.ok(entry.tooltip.value.includes(field));
  }
  assert.equal(row({ ...rows[0], since: Date.now() + 1000 }).description, '等待交互 · 0s');
  assert.equal(row({ ...rows[0], since: Date.now() - 90000 }).description, '等待交互 · 1m');
  assert.equal(summary([]).text, 'Pi 0');
  assert.equal(summary(rows.slice(2)).badge, undefined);
  assert.equal(summary(rows.slice(1)).text, 'Pi 3  $(mail) 1');
  const all = summary(rows);
  assert.equal(all.badge.value, 2);
  assert.equal(all.text, 'Pi 4  $(bell-dot) 1  $(mail) 1');
  assert.match(all.tooltip, /工作中 1\n空闲 1/);
}

// Black-box activation and terminal registration; no test exports or credentials.
exports.run = async () => {
  const extension = vscode.extensions.getExtension('agent-kit.pi-ade');
  await extension.activate();
  checkPresentation();
  await vscode.commands.executeCommand('piAde.sessions.focus');
  const terminal = vscode.window.createTerminal({ name: 'Pi ADE smoke', shellPath: '/bin/sh', shellArgs: [] });
  const pid = await terminal.processId;
  const path = `/tmp/pi-ade-${process.getuid()}/${pid}.sock`;
  try {
    await until(() => existsSync(path));
    assert.ok(statSync(path).isSocket());
  } finally {
    terminal.dispose();
  }
  await until(() => !existsSync(path));
  writeFileSync(process.env.PI_ADE_SMOKE_RESULT, 'passed');
};

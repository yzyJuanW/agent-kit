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

// Black-box smoke: no production test exports, terminal input or Pi credentials.
exports.run = async () => {
  const extension = vscode.extensions.getExtension('agent-kit.pi-ade');
  await extension.activate();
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

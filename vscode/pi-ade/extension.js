const vscode = require('vscode');
const { Sessions } = require('./sessions');
const { listen } = require('./terminal');

const states = {
  waiting: ['等待交互', 'question'],
  ended: ['本轮结束未读', 'mail'],
  working: ['工作中', 'sync'],
  idle: ['空闲', 'circle-outline'],
};

function row(item) {
  const [phase, icon] = states[item.phase];
  const seconds = Math.max(0, Math.floor((Date.now() - item.since) / 1000));
  const duration = seconds < 60 ? seconds + 's' : Math.floor(seconds / 60) + 'm';
  const entry = new vscode.TreeItem(item.label);
  entry.iconPath = new vscode.ThemeIcon(icon);
  entry.description = `${phase} · ${duration} · ${item.cwd}`;
  entry.tooltip = `${item.label}\n${entry.description}`;
  entry.command = { command: 'piAde.show', title: '定位终端', arguments: [item] };
  return entry;
}

async function launch() {
  const folders = vscode.workspace.workspaceFolders ?? [];
  const options = folders.map(f => ({ label: f.name, description: f.uri.fsPath, uri: f.uri }));
  const pick = await vscode.window.showQuickPick([...options, { label: '选择其他目录…', uri: undefined }],
    { title: '启动 Pi · 选择项目' });
  if (!pick) return;
  const cwd = pick.uri ?? (await vscode.window.showOpenDialog({
    canSelectFolders: true, canSelectFiles: false, canSelectMany: false,
  }))?.[0];
  if (cwd) vscode.window.createTerminal({ name: 'Pi', cwd, shellPath: 'pi', shellArgs: [] }).show();
}

/** @param {import('vscode').ExtensionContext} context */
function activate(context) {
  if (vscode.env.remoteName || process.platform === 'win32') return;
  const { window, commands } = vscode;
  const sessions = new Sessions();
  const hosts = new Map();
  let disposed = false;
  const changes = new vscode.EventEmitter();
  const log = window.createOutputChannel('Pi ADE');
  const status = window.createStatusBarItem(vscode.StatusBarAlignment.Left);
  status.command = 'piAde.sessions.focus';
  status.tooltip = 'Agents · 本轮结束不代表成功';

  function refresh() {
    changes.fire(undefined);
    const rows = sessions.list();
    const counts = Object.entries(states).map(([key, [name]]) =>
      name + ' ' + rows.filter(item => item.phase === key).length);
    status.text = '$(terminal) Pi · ' + counts.join(' · ');
    status.show();
  }

  function diagnose(error) {
    log.appendLine(String(error));
  }

  async function attach(terminal) {
    const pid = await terminal.processId;
    if (disposed || !pid || hosts.has(terminal) || !window.terminals.includes(terminal)) return;
    hosts.set(terminal, listen(pid, snapshot => {
      if (disposed) return;
      if (snapshot) sessions.update(terminal, snapshot);
      else sessions.disconnect(terminal);
      refresh();
    }, diagnose));
  }

  function detach(terminal) {
    hosts.get(terminal)?.dispose();
    hosts.delete(terminal);
    sessions.remove(terminal);
    refresh();
  }

  function read(terminal) {
    sessions.read(terminal);
    refresh();
  }

  const view = window.createTreeView('piAde.sessions', {
    treeDataProvider: {
      onDidChangeTreeData: changes.event,
      getTreeItem: row,
      getChildren: () => sessions.list(),
    },
  });
  const timer = setInterval(() => {
    if (view.visible && sessions.list().length) changes.fire(undefined);
  }, 5000);

  context.subscriptions.push(view, changes, log, status,
    commands.registerCommand('piAde.new', launch),
    commands.registerCommand('piAde.show', item => {
      if (!sessions.list().includes(item)) return;
      item.terminal.show();
      read(item.terminal);
    }),
    commands.registerCommand('piAde.rename', async item => {
      if (!item) return;
      const name = await window.showInputBox({ title: '会话显示名称', value: item.label });
      if (name?.trim() && sessions.list().includes(item)) {
        sessions.rename(item.terminal, name.trim());
        refresh();
      }
    }),
    // Do not sample activeTerminal: a hidden panel can retain a stale focus.
    window.onDidChangeActiveTerminal(read),
    window.onDidOpenTerminal(t => attach(t).catch(diagnose)),
    window.onDidCloseTerminal(detach),
    { dispose() {
      disposed = true;
      clearInterval(timer);
      for (const host of hosts.values()) host.dispose();
    } },
  );
  for (const terminal of window.terminals) attach(terminal).catch(diagnose);
  refresh();
}

module.exports = { activate };

const vscode = require('vscode');

const states = {
  waiting: ['等待交互', 'bell-dot', 'notificationsWarningIcon.foreground'],
  ended: ['本轮结束未读', 'mail', 'charts.blue'],
  working: ['工作中', 'pulse', 'charts.purple'],
  idle: ['空闲', 'circle-outline', 'descriptionForeground'],
};

function elapsed(since) {
  const seconds = Math.max(0, Math.floor((Date.now() - since) / 1000));
  if (seconds < 60) return seconds + 's';
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return minutes + 'm';
  return Math.floor(minutes / 60) + 'h' + (minutes % 60 ? minutes % 60 + 'm' : '');
}

function row(item) {
  const [phase, icon, color] = states[item.phase];
  const entry = new vscode.TreeItem(item.label);
  entry.iconPath = new vscode.ThemeIcon(icon, new vscode.ThemeColor(color));
  entry.description = `${phase} · ${elapsed(item.since)}`;
  // Keep aliases and paths literal, including URLs and Markdown syntax.
  // Each field stays on one line so it cannot close the code fence.
  const lines = [
    '名称  ' + item.label, '状态  ' + entry.description,
    '目录  ' + item.cwd, 'ID    ' + item.id, 'PID   ' + item.pid,
  ];
  entry.tooltip = new vscode.MarkdownString().appendCodeblock(
    lines.map(line => line.replaceAll('\r', '\\r').replaceAll('\n', '\\n')).join('\n'));
  entry.command = { command: 'piAde.show', title: '定位终端', arguments: [item] };
  return entry;
}

// Derive both surfaces from the same active rows, not from terminal focus.
function summary(rows) {
  const counts = { waiting: 0, ended: 0, working: 0, idle: 0 };
  for (const item of rows) counts[item.phase]++;
  const attention = counts.waiting + counts.ended;
  const detail = key => states[key][0] + ' ' + counts[key];
  const parts = ['Pi ' + rows.length];
  if (counts.waiting) parts.push('$(bell-dot) ' + counts.waiting);
  if (counts.ended) parts.push('$(mail) ' + counts.ended);
  return {
    text: parts.join('  '),
    tooltip: ['Pi 会话 · ' + rows.length, ...Object.keys(states).map(detail), '本轮结束不代表成功'].join('\n'),
    badge: attention ? { value: attention, tooltip: detail('waiting') + ' · ' + detail('ended') } : undefined,
  };
}

module.exports = { row, summary };

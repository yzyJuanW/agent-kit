// Terminal-only navigation. Raw mode belongs to one page at a time and is released
// before installation, so third-party commands inherit a normal terminal.
import { emitKeypressEvents } from 'node:readline';

export function componentTree(catalog, t) {
  const group = (label, children) => ({ label, children });
  const pick = predicate => catalog.filter(predicate);
  return group(t('全部组件', 'All components'), [
    group(t('通用 Skills', 'Shared skills'), pick(i => i.id === 'tmux' || i.id === 'source-compass')),
    group('Pi', [
      group(t('扩展', 'Extensions'), pick(i => i.links?.some(([src]) => src.startsWith('pi/extensions/')))),
      group(t('主题', 'Themes'), pick(i => ['eva-themes', 'eva-light'].includes(i.id))),
      group(t('偏好设置', 'Preferences'), pick(i => ['pi-ui', 'pi-model'].includes(i.id))),
      group(t('第三方包', 'Third-party packages'), pick(i => i.source)),
      ...pick(i => i.id === 'agents-pi'),
    ]),
    group('Codex', pick(i => ['agents-codex', 'codex-snippet'].includes(i.id))),
  ]);
}
export function leafIds(node) {
  return node.children ? node.children.flatMap(leafIds) : [node.id];
}
export function toggle(node, selected) {
  const ids = leafIds(node), all = ids.every(id => selected.has(id));
  for (const id of ids) all ? selected.delete(id) : selected.add(id);
}
export function treeRows(root, collapsed, selected) {
  const rows = [];
  function visit(node, prefix, branch, parent) {
    const ids = leafIds(node), count = ids.filter(id => selected.has(id)).length;
    const mark = count === 0 ? ' ' : count === ids.length ? '✓' : '-';
    rows.push({ node, parent, label: `${prefix}${branch}[${mark}] ${node.children ? (collapsed.has(node) ? '▸ ' : '▾ ') : ''}${node.label}` });
    if (node.children && !collapsed.has(node)) node.children.forEach((child, index) => {
      const last = index === node.children.length - 1;
      visit(child, prefix + (branch ? (branch === '└─ ' ? '   ' : '│  ') : ''), last ? '└─ ' : '├─ ', node);
    });
  }
  visit(root, '', '', null);
  return rows;
}

export function clearScreen() { process.stdout.write('\x1b[2J\x1b[H'); }
// Plan/error pages wrap instead of hiding long paths or risk disclosures.
export function wrapLines(lines, width = Math.max(1, (process.stdout.columns || 80) - 4)) {
  return lines.flatMap(line => {
    const parts = []; let part = '', used = 0;
    for (const char of String(line).replace(/[\x00-\x1f\x7f-\x9f]/g, ' ')) {
      const size = char.codePointAt(0) > 255 ? 2 : 1;
      if (used + size > width && part) { parts.push(part); part = ''; used = 0; }
      part += char; used += size;
    }
    return [...parts, part];
  });
}
// Keep each rendered line within the terminal width, including CJK labels. Strip
// control characters from filesystem/error text rather than interpreting escapes.
function fit(text, width) {
  let result = '', used = 0;
  for (const char of String(text).replace(/[\x00-\x1f\x7f-\x9f]/g, ' ')) {
    used += char.codePointAt(0) > 255 ? 2 : 1;
    if (used > width) break;
    result += char;
  }
  return result;
}

// A page returns on Enter/Esc. The caller owns navigation and persistent state.
// Scrolling follows the cursor, so long catalogs and plans fit small terminals.
export function page(title, rows, state, footer, onKey) {
  const input = process.stdin, output = process.stdout;
  if (!input.isTTY || !output.isTTY) throw new Error('Interactive menus require a TTY');
  emitKeypressEvents(input);
  const wasRaw = input.isRaw;
  return new Promise((resolve, reject) => {
    const render = () => {
      const items = rows();
      state.cursor = Math.max(0, Math.min(state.cursor || 0, items.length - 1));
      const width = Math.max(1, (output.columns || 80) - 1);
      const hints = wrapLines([typeof footer === 'function' ? footer() : footer], width);
      const height = Math.max(1, (output.rows || 24) - hints.length - 4);
      const start = Math.max(0, state.cursor - height + 1);
      const lines = [title, '', ...items.slice(start, start + height).map((item, i) => `${start + i === state.cursor ? '> ' : '  '}${item.label}`), '', ...hints];
      clearScreen();
      output.write(lines.map(line => fit(line, width)).join('\n'));
    };
    const finish = (value, error) => {
      input.off('keypress', keypress); output.off('resize', render);
      input.setRawMode(!!wasRaw); input.pause();
      output.write('\x1b[?25h\n');
      if (error) reject(error); else resolve(value);
    };
    const keypress = (text, key = {}) => {
      try {
        if (key.ctrl && key.name === 'c') { finish('quit'); return; }
        if (key.name === 'escape') { finish('back'); return; }
        const result = onKey?.(text, key);
        if (result !== undefined) { finish(result); return; }
        if (key.name === 'up') state.cursor--;
        if (key.name === 'down') state.cursor++;
        if (key.name === 'return') { finish('enter'); return; }
        render();
      } catch (error) { finish('back', error); }
    };
    input.setRawMode(true); input.resume(); output.write('\x1b[?25l');
    input.on('keypress', keypress); output.on('resize', render); render();
  });
}

export async function selectComponents(root, state, t) {
  const rows = () => treeRows(root, state.collapsed, state.selected);
  return page(t('安装组件', 'Install components'), rows, state,
    t('↑↓ 移动 · 空格 勾选 · ←→ 折叠/展开 · Enter 预览 · Esc 返回', '↑↓ Move · Space Select · ←→ Collapse/expand · Enter Preview · Esc Back'),
    (text, key) => {
      const row = rows()[state.cursor || 0];
      if (key.name === 'space') toggle(row.node, state.selected);
      if (key.name === 'left') {
        if (row.node.children && !state.collapsed.has(row.node)) state.collapsed.add(row.node);
        else if (row.parent) state.cursor = rows().findIndex(r => r.node === row.parent);
      }
      if (key.name === 'right' && row.node.children) {
        if (state.collapsed.has(row.node)) state.collapsed.delete(row.node);
        else if (row.node.children.length) state.cursor++;
      }
    });
}

export async function confirm(t) {
  let answer = '';
  return page(t('确认执行', 'Confirm execution'), () => [{ label: t('接受预览中的变更及风险？输入 yes 后按 Enter。', 'Accept the previewed changes and risks? Type yes, then Enter.') }], { cursor: 0 },
    () => `${answer}  |  Esc ${t('返回', 'Back')}`,
    (text, key) => {
      if (key.name === 'return') return answer === 'yes' ? 'yes' : 'back';
      if (key.name === 'backspace') answer = answer.slice(0, -1);
      else if (text && !key.ctrl && !key.meta && /^[a-z]+$/.test(text)) answer += text;
    });
}

#!/usr/bin/env node
// User-level installer. Plans are read-only; each mutation is journaled before execution.
// Backups contain original bytes (base64), permissions and link targets, never link contents.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { createInterface } from 'node:readline/promises';
import { componentTree, page, selectComponents, confirm, clearScreen, wrapLines } from './installer-ui.mjs';

// One installer and one execution path; only user-facing text changes language.
// CLI language overrides POSIX locale precedence. Unknown/unset locales use English.
function languageOptions(argv) {
  const locale = process.env.LC_ALL || process.env.LC_MESSAGES || process.env.LANG || '';
  let language = /^zh(?:[_.-]|$)/i.test(locale) ? 'zh' : 'en';
  const args = [];
  let error = false;
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--lang' || argv[i].startsWith('--lang=')) {
      const value = argv[i] === '--lang' ? argv[++i] : argv[i].slice(7);
      if (value === 'zh' || value === 'en') language = value;
      else error = true;
    } else args.push(argv[i]);
  }
  return { language, args, error };
}
const options = languageOptions(process.argv.slice(2));
const t = (zh, en) => options.language === 'zh' ? zh : en;

const repo = path.dirname(fileURLToPath(import.meta.url));
const home = os.homedir();
const backupRoot = path.join(home, '.local/state/agent-kit/backups');
const settingsPath = path.join(home, '.pi/agent/settings.json');
const legacySkills = ['.codex/skills/tmux', '.pi/agent/skills/tmux'].map(relative => path.join(home, relative));
const defaults = JSON.parse(fs.readFileSync(path.join(repo, 'pi/settings.json'), 'utf8'));
const catalog = [
  { id: 'tmux', label: t('共享 tmux Skill', 'Shared tmux skill'), links: [['skills/tmux', '.agents/skills/tmux']], needs: ['tmux'] },
  { id: 'source-compass', label: t('共享 Source Compass Skill', 'Shared Source Compass skill'), links: [['skills/source-compass', '.agents/skills/source-compass']], needs: ['python3', 'git'] },
  ...['tmux-pick', 'skill-mentions', 'codex-usage', 'codex-fast', 'thinking-down', 'circled-numbers', 'desktop-notify', 'network-check', 'sudo-terminal', 'process-fold', 'pi-ade'].map(id => ({ id, label: t(`Pi 扩展 ${id}`, `Pi extension ${id}`), links: [[`pi/extensions/${id}.ts`, `.pi/agent/extensions/${id}.ts`]], needs: id === 'tmux-pick' ? ['pi', 'tmux'] : ['pi'] })),
  { id: 'cjk-bold-compat', label: t('Pi 扩展 cjk-bold-compat', 'Pi extension cjk-bold-compat'), links: ['index.ts', 'README.md'].map(file => [`pi/extensions/cjk-bold-compat/${file}`, `.pi/agent/extensions/cjk-bold-compat/${file}`]), needs: ['pi'] },
  { id: 'table-borders', label: t('Pi 扩展 table-borders（实验）', 'Pi extension table-borders (experimental)'), links: [['pi/extensions/table-borders', '.pi/agent/extensions/table-borders']], needs: ['pi'] },
  { id: 'eva-themes', label: t('安装 Eva 主题（不启用）', 'Install Eva themes (without activation)'), copies: ['eva-light', 'eva-mist', 'eva-dark'].map(n => [`pi/themes/${n}.json`, `.pi/agent/themes/${n}.json`]), needs: ['pi'] },
  { id: 'eva-light', label: t('启用 Eva 浅色主题（需安装主题）', 'Activate Eva Light (theme installation required)'), keys: ['theme'], needs: ['pi'] },
  { id: 'pi-ui', label: t('Pi 界面偏好', 'Pi interface preferences'), keys: ['hideThinkingBlock', 'showHardwareCursor'], needs: ['pi'] },
  { id: 'pi-model', label: t('Pi 默认模型及 Provider（请自行确认账号可用）', 'Pi default model and provider (verify account availability yourself)'), keys: ['defaultProvider', 'defaultModel'], needs: ['pi'] },
  ...['pi', 'codex'].map(tool => ({ id: `agents-${tool}`, label: t(`${tool} 全局 AGENTS.md（影响所有项目）`, `${tool} global AGENTS.md (affects all projects)`), links: [['AGENTS.md', tool === 'pi' ? '.pi/agent/AGENTS.md' : '.codex/AGENTS.md']] })),
  { id: 'codex-snippet', label: t('Codex 待合并片段（不改 config.toml）', 'Codex snippet for manual merging (leaves config.toml untouched)'), copies: [['codex/config.toml.example', '.codex/agent-kit-preferences.toml']] },
  ...defaults.packages.map(source => ({ id: source.slice(4), label: t(`第三方 ${source}`, `Third-party ${source}`), source, needs: ['pi'] })),
];

function stat(file) {
  try { return fs.lstatSync(file); } catch (e) { if (e.code === 'ENOENT') return null; throw e; }
}
function snapshot(file) {
  const s = stat(file);
  if (!s) return { type: 'absent' };
  if (s.isSymbolicLink()) return { type: 'link', target: fs.readlinkSync(file) };
  if (s.isDirectory()) return { type: 'directory', mode: s.mode & 0o777, entries: Object.fromEntries(fs.readdirSync(file).sort().map(name => [name, snapshot(path.join(file, name))])) };
  if (!s.isFile()) throw new Error(t(`不是普通文件或软链接：${file}`, `Not a regular file or symlink: ${file}`));
  return { type: 'file', data: fs.readFileSync(file).toString('base64'), mode: s.mode & 0o777 };
}
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Refuse symlinked parents rather than accidentally modifying a different tree.
function checkParents(file) {
  if (!file.startsWith(home + path.sep)) throw new Error(t(`目标不在 HOME 内：${file}`, `Target is outside HOME: ${file}`));
  let parent = path.dirname(file);
  while (parent !== home) {
    const s = stat(parent);
    if (s && (!s.isDirectory() || s.isSymbolicLink())) throw new Error(t(`父路径不是实际目录：${parent}`, `Parent is not a real directory: ${parent}`));
    parent = path.dirname(parent);
  }
  parent = path.dirname(file);
  while (!stat(parent)) parent = path.dirname(parent);
  fs.accessSync(parent, fs.constants.W_OK | fs.constants.X_OK);
}
function atomic(file, data, mode = 0o600) {
  const tmp = `${file}.${randomUUID()}.tmp`;
  try {
    fs.writeFileSync(tmp, data, { mode, flag: 'wx' });
    fs.chmodSync(tmp, mode);
    fs.renameSync(tmp, file);
  } finally { if (stat(tmp)) fs.unlinkSync(tmp); }
}
function apply(file, state) {
  checkParents(file);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  // Replace the directory as one journaled resource; never follow destination links.
  if (stat(file)?.isDirectory()) fs.rmSync(file, { recursive: true });
  if (state.type === 'directory') {
    if (stat(file)) fs.unlinkSync(file);
    fs.mkdirSync(file);
    for (const [name, child] of Object.entries(state.entries)) apply(path.join(file, name), child);
    fs.chmodSync(file, state.mode);
  } else if (state.type === 'file') atomic(file, Buffer.from(state.data, 'base64'), state.mode);
  else {
    if (stat(file)) fs.unlinkSync(file);
    if (state.type === 'link') fs.symlinkSync(state.target, file);
  }
}
function readSettings() {
  const s = snapshot(settingsPath);
  if (s.type === 'link') throw new Error(t(`不穿透 settings 软链接，请先人工处理：${settingsPath}`, `Refusing to write through settings symlink; resolve manually: ${settingsPath}`));
  const value = s.type === 'absent' ? {} : JSON.parse(Buffer.from(s.data, 'base64').toString());
  if (!value || Array.isArray(value) || typeof value !== 'object') throw new Error(t('Pi settings 必须是 JSON 对象', 'Pi settings must be a JSON object'));
  if (value.packages !== undefined && (!Array.isArray(value.packages) || value.packages.some(p => typeof p !== 'string' && (!p || typeof p.source !== 'string')))) throw new Error(t('Pi packages 格式无效', 'Invalid Pi packages format'));
  return value;
}
function executable(name) {
  return (process.env.PATH || '').split(path.delimiter).some(dir => {
    try { fs.accessSync(path.join(dir, name), fs.constants.X_OK); return fs.statSync(path.join(dir, name)).isFile(); } catch { return false; }
  });
}
// Npm identity ignores versions, so an existing pinned/filtered declaration is preserved.
function packageName(source) {
  if (!source.startsWith('npm:')) return source;
  const name = source.slice(4);
  const at = name.indexOf('@', name.startsWith('@') ? 1 : 0);
  return at < 0 ? name : name.slice(0, at);
}
function configured(settings, source) {
  return (settings.packages || []).some(p => packageName(typeof p === 'string' ? p : p.source) === packageName(source));
}
// Versions travel with the resource: directories use VERSION; standalone TS
// entries (including cjk-bold-compat's split install) use a first-line marker.
// Never infer an installed version from this checkout or an install receipt.
function resourceVersion(resource, directory) {
  const marker = directory ? path.join(resource, 'VERSION') : resource;
  let text;
  try { text = fs.readFileSync(marker, 'utf8'); }
  catch (error) { if (['ENOENT', 'ENOTDIR'].includes(error.code)) return null; throw error; }
  const value = directory ? text.trim() : /^\/\/ @version (.*)$/.exec(text.split('\n', 1)[0])?.[1];
  if (value === undefined) return null;
  if (!/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(value)) throw new Error(t(`版本格式无效：${marker}`, `Invalid version format: ${marker}`));
  return value;
}
function compareVersions(a, b) {
  const left = a.split('.').map(BigInt), right = b.split('.').map(BigInt);
  for (let i = 0; i < 3; i++) if (left[i] !== right[i]) return left[i] > right[i] ? 1 : -1;
  return 0;
}
function replacementPolicy(item, messages) {
  const [src, dst] = item.links?.[0] || [];
  if (!src || !(src.startsWith('skills/') || src.startsWith('pi/extensions/'))) return {};
  const source = path.join(repo, src), target = path.join(home, dst);
  const directory = fs.statSync(source).isDirectory();
  const next = resourceVersion(source, directory);
  if (!next) throw new Error(t(`源资源缺少版本：${src}`, `Source resource has no version: ${src}`));
  if (!stat(target)) return {};
  const current = resourceVersion(target, directory);
  if (!current) {
    messages.push(t(`${item.id}：目标没有版本号，将使用 ${next} 覆盖；原内容仍会备份。`, `${item.id}: target is unversioned; replacing with ${next}; original contents will be backed up.`));
    return { allowReplacement: true };
  }
  const order = compareVersions(next, current);
  if (order > 0) messages.push(t(`${item.id}：升级 ${current} → ${next}，允许覆盖（仍先备份）。`, `${item.id}: upgrade ${current} → ${next}; replacement allowed (backed up first).`));
  if (order < 0) messages.push(t(`警告：${item.id} 将降级 ${current} → ${next}，可能丢失新功能或本地修改；必须输入 yes，--yes 和 --replace 不能跳过降级确认。`, `WARNING: ${item.id} will downgrade ${current} → ${next}; newer features or local edits may be lost. Type yes; --yes and --replace cannot bypass downgrade confirmation.`));
  return { allowReplacement: order !== 0, downgrade: order < 0 };
}
function plan(items, link = false) {
  const actions = [], messages = [], errors = [];
  const add = (target, after, label, merge = false, policy = {}) => {
    checkParents(target);
    const before = snapshot(target);
    if (before.type === 'directory' && ![path.join(home, '.agents/skills/tmux'), path.join(home, '.agents/skills/source-compass'), path.join(home, '.pi/agent/extensions/table-borders'), ...legacySkills].includes(target)) throw new Error(t(`目标是目录：${target}`, `Target is a directory: ${target}`));
    if (equal(before, after)) { messages.push(t(`一致，跳过：${label}`, `Unchanged, skipping: ${label}`)); return; }
    actions.push({ target, before, after, label, conflict: !merge && !policy.allowReplacement && before.type !== 'absent', downgrade: !!policy.downgrade && before.type !== 'absent' });
  };
  for (const item of items) {
    try {
      for (const cmd of item.needs || []) if (!executable(cmd)) throw new Error(t(`缺少命令 ${cmd}`, `Missing command: ${cmd}`));
      if ((item.needs || []).includes('pi') && process.env.PI_CODING_AGENT_DIR) throw new Error(t('请取消 PI_CODING_AGENT_DIR，安装器只支持默认用户目录', 'Unset PI_CODING_AGENT_DIR; only the default user directory is supported'));
      if (item.id === 'table-borders') {
        const renderer = path.join(home, '.pi/agent/npm/node_modules/pi-better-render');
        if (!configured(readSettings(), 'npm:pi-better-render') || !fs.existsSync(path.join(renderer, 'src/pi/index.ts')) || !fs.existsSync(path.join(renderer, 'src/core/render/table.ts'))) {
          throw new Error(t('请先安装或修复 pi-better-render：node install.mjs install pi-better-render；已有声明但缺少缓存时请使用 Pi 包管理命令修复，再单独安装 table-borders。', 'Install or repair pi-better-render first: node install.mjs install pi-better-render; use Pi package management to repair a declared package with missing cache, then install table-borders separately.'));
        }
        messages.push(t('table-borders：保留已安装的 pi-better-render，关闭其直接扩展入口，由补丁代为加载；不修改上游源码。', 'table-borders: keep the installed pi-better-render package, disable its direct extension entry, and load it through the patch; upstream source is unchanged.'));
      }
      // One decision covers every resource file, including split extensions.
      const policy = replacementPolicy(item, messages);
      for (const [src, dst] of [...(item.links || []), ...(item.id === 'eva-themes' ? item.copies : [])]) {
        const source = path.join(repo, src);
        fs.accessSync(source);
        add(path.join(home, dst), link ? { type: 'link', target: source } : snapshot(source), `${item.label} (${link ? t('软链接', 'symlink') : t('复制', 'copy')})`, false, policy);
        messages.push(link ? t(`${item.id}：软链接会跟随仓库更新，请勿移动仓库`, `${item.id}: symlinks track repository updates; do not move the repository`) : t(`${item.id}：复制后需重新安装以更新`, `${item.id}: reinstall to update copied resources`));
      }
      for (const [src, dst] of item.id === 'eva-themes' ? [] : item.copies || []) {
        const target = path.join(home, dst), before = snapshot(target);
        add(target, { type: 'file', data: fs.readFileSync(path.join(repo, src)).toString('base64'), mode: before.type === 'file' ? before.mode : 0o600 }, item.label);
      }
      // Install the canonical resource before removing duplicates. Each old location
      // is independently journaled, so failure/recovery retains its original content.
      if (item.id === 'tmux') {
        for (const target of legacySkills) if (stat(target)) {
          add(target, { type: 'absent' }, t('迁移 tmux：备份并移除旧位置（统一目录使用仓库版本，不合并旧修改）', 'Migrate tmux: back up and remove old location (canonical directory uses repository version; local edits are not merged)'));
        }
      }
      if (item.id === 'eva-light' && !items.some(i => i.id === 'eva-themes') && !fs.existsSync(path.join(home, '.pi/agent/themes/eva-light.json'))) throw new Error(t('请同时选择 eva-themes，或先安装主题', 'Select eva-themes too, or install the theme first'));
      if (item.id === 'tmux-pick') messages.push(t('tmux-pick：建议配合 tmux Skill 使用', 'tmux-pick: recommended with the tmux skill'));
      if (item.source) {
        const settings = readSettings();
        checkParents(settingsPath);
        if (configured(settings, item.source)) messages.push(t(`已声明，跳过（未验证运行时加载）：${item.source}`, `Already configured, skipping (runtime loading not verified): ${item.source}`));
        else actions.push({ command: ['pi', 'install', item.source], target: settingsPath, label: item.label });
      }
    } catch (e) { errors.push(`${item.id}: ${e.message}`); }
  }
  const keys = [...new Set(items.flatMap(i => i.keys || []))];
  const tableBorders = items.some(item => item.id === 'table-borders');
  if (keys.length || tableBorders) {
    try {
      const value = readSettings(), before = snapshot(settingsPath);
      const changed = keys.filter(k => !equal(value[k], defaults[k]));
      for (const k of changed) { messages.push(t(`配置键 ${k} → ${JSON.stringify(defaults[k])}（原值不输出，避免泄露）`, `Setting ${k} → ${JSON.stringify(defaults[k])} (old value hidden to protect secrets)`)); value[k] = defaults[k]; }
      // Merge once with preferences so neither settings edit can overwrite the
      // other. Preserve the renderer's version pin and every unrelated filter.
      let rendererChanged = false;
      if (tableBorders) {
        value.packages = (value.packages || []).map(entry => {
          const resource = typeof entry === 'string' ? { source: entry } : entry;
          if (packageName(resource.source) !== 'pi-better-render') return entry;
          const filtered = { ...resource, extensions: [] };
          rendererChanged ||= !equal(entry, filtered);
          return filtered;
        });
      }
      if (changed.length || rendererChanged) add(settingsPath, { type: 'file', data: Buffer.from(JSON.stringify(value, null, 2) + '\n').toString('base64'), mode: before.type === 'file' ? before.mode : 0o600 }, tableBorders ? t('合并 Pi 配置并关闭 pi-better-render 直接入口', 'Merge Pi settings and disable the direct pi-better-render entry') : t('合并 Pi 选中配置键', 'Merge selected Pi settings'), true);
      else messages.push(t('选中配置键一致，跳过', 'Selected settings unchanged, skipping'));
    } catch (e) { errors.push(t(`Pi 配置：${e.message}`, `Pi settings: ${e.message}`)); }
  }
  // Local edits precede external commands, which may themselves mutate settings.
  actions.sort((a, b) => Number(!!a.command) - Number(!!b.command));
  return { actions, messages, errors };
}
function show(p, console = globalThis.console) {
  for (const m of p.messages) console.log(`${t('提示', 'Note')}: ${m}`);
  for (const a of p.actions) console.log(`${a.conflict ? t('冲突', 'Conflict') : t('计划', 'Plan')}: ${a.label}\n  ${a.command ? a.command.join(' ') : a.target}`);
  if (p.actions.some(a => a.command)) console.log(t('风险：第三方命令联网、版本未锁定，可能执行安装脚本；仅备份已知 settings 文件，不能完整撤销外部影响。', 'Risk: third-party commands use the network, have unpinned versions, and may run installation scripts. Only the known settings file is backed up; external effects cannot be fully undone.'));
  for (const e of p.errors) console.error(`${t('阻断', 'Blocked')}: ${e}`);
}
function secureBackups() {
  checkParents(path.join(backupRoot, 'placeholder'));
  fs.mkdirSync(backupRoot, { recursive: true, mode: 0o700 });
  fs.chmodSync(backupRoot, 0o700);
}
function save(batch) { atomic(path.join(backupRoot, batch.id, 'manifest.json'), JSON.stringify(batch, null, 2) + '\n'); }
function newBatch(kind) {
  const batch = { version: 1, id: `${new Date().toISOString().replace(/[:.]/g, '-')}-${randomUUID().slice(0, 8)}`, home, kind, status: 'running', entries: [] };
  fs.mkdirSync(path.join(backupRoot, batch.id), { mode: 0o700 });
  save(batch);
  return batch;
}
function locked(fn) {
  secureBackups();
  const lock = path.join(backupRoot, '.lock');
  let fd;
  try { fd = fs.openSync(lock, 'wx', 0o600); } catch (e) {
    if (e.code === 'EEXIST') throw new Error(t(`另一个操作运行中，或上次异常退出。确认没有安装器进程后手动删除 ${lock}`, `Another operation is running, or a previous one was interrupted. Remove ${lock} manually only after confirming no installer is running`));
    throw e;
  }
  try { fs.writeFileSync(fd, String(process.pid)); return fn(); }
  finally { fs.closeSync(fd); fs.unlinkSync(lock); }
}
// The journal is saved BEFORE touching each target. Interrupted entries lack `after`
// and require explicit conflict approval on restore. Completed entries detect later edits.
function execute(actions, kind) {
  return locked(() => {
    const batch = newBatch(kind);
    console.log(t(`备份批次：${batch.id}`, `Backup batch: ${batch.id}`));
    try {
      for (const action of actions) {
        checkParents(action.target);
        const before = snapshot(action.target);
        if (action.before && !equal(before, action.before)) throw new Error(t(`预览后目标发生变化：${action.target}`, `Target changed after preview: ${action.target}`));
        const entry = { target: action.target, before, command: action.command, status: 'pending' };
        batch.entries.push(entry); save(batch);
        let failure;
        try {
          if (action.command) {
            const result = spawnSync(action.command[0], action.command.slice(1), { cwd: home, stdio: 'inherit', shell: false });
            if (result.error) throw result.error;
            if (result.status !== 0) throw new Error(t(`命令失败（exit=${result.status}, signal=${result.signal}）：${action.command.join(' ')}`, `Command failed (exit=${result.status}, signal=${result.signal}): ${action.command.join(' ')}`));
            if (!configured(readSettings(), action.command[2])) throw new Error(t('命令成功但未找到包声明', 'Command succeeded but package declaration was not found'));
          } else apply(action.target, action.after);
        } catch (e) { failure = e; }
        entry.after = snapshot(action.target);
        entry.status = failure ? 'failed' : 'done';
        if (failure) entry.error = failure.message;
        save(batch);
        if (failure) throw failure;
        if (!action.command && !equal(entry.after, action.after)) throw new Error(t(`写入验证失败：${action.target}`, `Write verification failed: ${action.target}`));
        console.log(t(`完成：${action.label}`, `Completed: ${action.label}`));
      }
      batch.status = 'done'; save(batch);
    } catch (e) {
      batch.status = 'failed'; batch.error = e.message; save(batch);
      throw e;
    } finally { console.log(t(`恢复：node install.mjs restore ${batch.id}\n新建的空目录不会删除；外部包不自动卸载。`, `Restore: node install.mjs restore ${batch.id}\nNew empty directories are retained; external packages are not automatically uninstalled.`)); }
  });
}
// Directory backups are recursive, but entry names must never escape their root.
function validateDirectory(state) {
  if (state.type !== 'directory') return;
  if (!Number.isInteger(state.mode) || !state.entries || typeof state.entries !== 'object' || Array.isArray(state.entries)) throw new Error('Invalid directory backup');
  for (const [name, child] of Object.entries(state.entries)) {
    if (!name || name === '.' || name === '..' || name.includes('/') || !child || !['file', 'link', 'directory'].includes(child.type)) throw new Error('Invalid directory entry');
    if (child.type === 'file' && (typeof child.data !== 'string' || !Number.isInteger(child.mode))) throw new Error('Invalid file backup');
    if (child.type === 'link' && typeof child.target !== 'string') throw new Error('Invalid link backup');
    validateDirectory(child);
  }
}
function loadBatch(id) {
  if (!/^[a-zA-Z0-9-]+$/.test(id)) throw new Error(t('无效批次 ID', 'Invalid batch ID'));
  checkParents(path.join(backupRoot, id, 'manifest.json'));
  const file = path.join(backupRoot, id, 'manifest.json');
  if (stat(file)?.isSymbolicLink()) throw new Error(t('备份清单不能是软链接', 'Backup manifest must not be a symlink'));
  const b = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (b.version !== 1 || b.home !== home || !Array.isArray(b.entries)) throw new Error(t('备份版本或 HOME 不匹配', 'Backup version or HOME does not match'));
  const allowed = new Set([settingsPath, ...legacySkills, ...catalog.flatMap(i => [...(i.links || []), ...(i.copies || [])].map(([, dst]) => path.join(home, dst)))]);
  for (const e of b.entries) {
    if (!allowed.has(e.target)) throw new Error(t(`清单中有非管理目标：${e.target}`, `Manifest contains an unmanaged target: ${e.target}`));
    for (const s of [e.before, e.after].filter(Boolean)) if (!['absent', 'file', 'link', 'directory'].includes(s.type) || (s.type === 'file' && (typeof s.data !== 'string' || !Number.isInteger(s.mode))) || (s.type === 'link' && typeof s.target !== 'string')) throw new Error(t('无效备份状态', 'Invalid backup state'));
    for (const state of [e.before, e.after].filter(Boolean)) validateDirectory(state);
    if (!e.before) throw new Error(t('缺少原始状态', 'Missing original state'));
  }
  return b;
}
function restorePlan(batch) {
  // Several package commands can touch settings. Restore its earliest original state,
  // comparing the current file with its latest recorded result only once.
  const targets = new Map();
  for (const e of batch.entries) {
    const first = targets.get(e.target);
    targets.set(e.target, { ...e, before: first ? first.before : e.before });
  }
  const actions = [];
  for (const e of [...targets.values()].reverse()) {
    checkParents(e.target);
    const current = snapshot(e.target);
    if (equal(current, e.before)) continue;
    actions.push({ target: e.target, before: current, after: e.before, label: t(`恢复 ${e.target}`, `Restore ${e.target}`), conflict: !e.after || !equal(current, e.after) });
  }
  return { actions, messages: [t('整文件恢复；后续修改冲突默认阻断。恢复前会创建新的备份批次。第三方包不自动卸载。', 'Whole-file restore; later edits block recovery by default. A new backup batch is created before restoring. Third-party packages are not automatically uninstalled.')], errors: [] };
}
// Menu pages share the exact planner/executor used by explicit CLI commands.
// Navigation never mutates files; only the final typed confirmation executes.
async function interactive(start = 'home', flags = new Set()) {
  const root = componentTree(catalog, t);
  const modeState = { cursor: flags.has('--link') ? 1 : 0 };
  const selection = { cursor: 0, selected: new Set(), collapsed: new Set() };
  const homeState = { cursor: 0 }, backupState = { cursor: 0 };
  const footer = t('↑↓ 移动/滚动 · Enter 继续 · Esc 返回', '↑↓ Move/scroll · Enter Continue · Esc Back');
  const view = (title, lines, state = { cursor: 0 }, wrap = false) => page(title, () => (wrap ? wrapLines(lines) : lines).map(label => ({ label })), state, footer);
  const preview = async (p, kind, details = []) => {
    const lines = [...details];
    show(p, { log: text => lines.push(...text.split('\n')), error: text => lines.push(...text.split('\n')) });
    const conflict = p.actions.some(a => a.conflict) && !flags.has('--replace');
    if (p.errors.length) lines.push(t('请先解决以上阻断错误；本次不能继续安装。', 'Resolve blocking errors above before continuing.'));
    else if (conflict) lines.push(kind === 'install'
      ? t('存在冲突：继续后可选择备份并替换冲突项；默认不覆盖。', 'Conflicts detected: continue to choose backup and replacement; no overwrite by default.')
      : t('冲突阻断：请先比较文件；确需替换时以 --replace 重新运行。', 'Blocked by conflicts: compare files first; rerun with --replace only if intended.'));
    if (!p.actions.length) lines.push(t('无需变更', 'No changes needed'));
    const state = { cursor: 0 };
    while (true) {
      const result = await view(t('计划与检查结果', 'Plan and checks'), lines, state, true);
      if (result === 'quit') return 'quit';
      if (result === 'back' || kind === 'doctor' || flags.has('--dry-run') || p.errors.length || (conflict && kind !== 'install') || !p.actions.length) return 'back';
      // Approval applies only to this plan, never to subsequent menu installs.
      if (conflict) {
        const choice = { cursor: 0 };
        const decision = await view(t('如何处理冲突？', 'Resolve installation conflicts'), [
          t('返回计划，不覆盖', 'Return to plan without overwriting'),
          t('备份并替换冲突项，继续安装', 'Back up and replace conflicts, then install'),
        ], choice);
        if (decision === 'quit') return 'quit';
        if (decision !== 'enter' || choice.cursor === 0) continue;
      }
      const approval = await confirm(t);
      if (approval === 'quit') return 'quit';
      if (approval !== 'yes') continue;
      clearScreen();
      let exitAfterExecution = false;
      try {
        execute(p.actions, kind);
        exitAfterExecution = kind === 'install';
        console.log(t('请重启 Agent 或 /reload，并验证资源加载。Codex 片段需人工合并。', 'Restart the agent or /reload and verify resource loading. Merge the Codex snippet manually.'));
      } catch (error) {
        console.error(`${t('错误', 'Error')}: ${error.message}`);
      }
      // Do not redraw here: retain execution output and recovery commands until
      // the user acknowledges them. Raw menu input is not active during execute.
      await ask(exitAfterExecution
        ? t('按 Enter 退出：', 'Press Enter to exit: ')
        : t('按 Enter 返回（执行日志请先保存）：', 'Press Enter to return (save execution logs first): '));
      return exitAfterExecution ? 'quit' : 'back';
    }
  };
  let current = start;
  while (true) {
    try {
      if (current === 'home') {
        const result = await view('Agent Kit', [t('安装组件', 'Install components'), t('检查环境', 'Check environment'), t('备份与恢复', 'Backups and restore'), t('退出', 'Exit')], homeState);
        if (result !== 'enter' || homeState.cursor === 3) return;
        current = ['install', 'doctor', 'backups'][homeState.cursor];
      } else if (current === 'install') {
        const result = await selectComponents(root, selection, t);
        if (result === 'quit') return;
        if (result === 'back') { current = 'home'; continue; }
        if (!selection.selected.size) continue;
        const mode = await view(t('安装方式', 'Installation mode'), [t('复制（默认，独立于仓库）', 'Copy (default, independent of repository)'), t('软链接（跟随仓库更新）', 'Symlink (tracks repository updates)')], modeState);
        if (mode === 'quit') return;
        if (mode === 'back') continue;
        if (await preview(plan(catalog.filter(i => selection.selected.has(i.id)), modeState.cursor === 1), 'install') === 'quit') return;
      } else if (current === 'doctor') {
        if (await preview(plan(catalog), 'doctor') === 'quit') return;
        current = 'home';
      } else {
        const batches = backupBatches();
        const result = await view(t('备份与恢复', 'Backups and restore'), batches.length ? batches.map(b => `${b.id}  ${b.kind}  ${b.status}  ${b.entries.length}`) : [t('暂无备份', 'No backups yet')], backupState);
        if (result === 'quit') return;
        if (result === 'back' || !batches.length) { current = 'home'; continue; }
        const batch = batches[backupState.cursor];
        if (await preview(restorePlan(batch), 'restore', [`${batch.id}  ${batch.kind}  ${batch.status}`, ...batch.entries.map(entry => `${entry.status}  ${entry.target}`)]) === 'quit') return;
      }
    } catch (error) {
      if (await view(t('错误', 'Error'), [error.message], { cursor: 0 }, true) === 'quit') return;
      current = 'home';
    }
  }
}
function backupBatches() {
  if (!stat(backupRoot)) return [];
  checkParents(path.join(backupRoot, 'placeholder'));
  return fs.readdirSync(backupRoot).filter(n => !n.startsWith('.')).sort().map(loadBatch);
}
async function ask(prompt) {
  const rl = createInterface({ input: process.stdin, output: process.stdout });
  try { return await rl.question(prompt); } finally { rl.close(); }
}
function usage() {
  console.log(t('Node.js >=20，macOS/Linux，用户级安装', 'Node.js >=20, macOS/Linux, user-level installation'));
  console.log(t('本地资源默认复制；--link 改用软链接。', 'Local resources are copied by default; --link selects symlinks.'));
  console.log(`node install.mjs\nnode install.mjs menu [--dry-run] [--replace]\nnode install.mjs list\nnode install.mjs install [IDs...] [--dry-run] [--yes] [--replace]\nnode install.mjs doctor [IDs...]\nnode install.mjs backups\nnode install.mjs restore <batch-id> [--dry-run] [--yes] [--replace]`);
  console.log(t('--lang zh|en 可放在任意命令前后；默认跟随 LC_ALL、LC_MESSAGES、LANG，非中文环境使用英文。\n--replace 明确允许冲突替换，仍先备份；--yes 仅在显式指定组件或恢复批次时跳过最终确认，菜单始终要求确认。\n无参数进入主菜单；无组件参数的 install 使用树状多选，默认不选择任何项。', '--lang zh|en may appear before or after any command; defaults to LC_ALL, LC_MESSAGES, then LANG, using English for non-Chinese locales.\n--replace explicitly allows conflicting replacements, still with backups; --yes skips final confirmation only with explicit components or a restore batch; menus always require confirmation.\nNo arguments opens the main menu; install without component IDs uses tree multi-selection, with nothing selected by default.'));
}
async function main() {
  if (options.error) throw new Error(t('--lang 需要 zh 或 en', '--lang requires zh or en'));
  if (!['darwin', 'linux'].includes(process.platform)) throw new Error(t('仅支持 macOS/Linux', 'Only macOS/Linux are supported'));
  const [command = process.stdin.isTTY && process.stdout.isTTY ? 'menu' : 'help', ...args] = options.args;
  const flags = new Set(args.filter(a => a.startsWith('--')));
  for (const f of flags) if (!['--dry-run', '--yes', '--replace', '--link'].includes(f)) throw new Error(t(`未知参数 ${f}`, `Unknown option: ${f}`));
  const ids = args.filter(a => !a.startsWith('--'));
  if (command === 'menu') {
    if (!process.stdin.isTTY || !process.stdout.isTTY) throw new Error(t('交互菜单需要终端', 'Interactive menus require a TTY'));
    return interactive('home', flags);
  }
  if (command === 'help') { usage(); return; }
  if (command === 'list') {
    for (const i of catalog) {
      const src = i.links?.[0]?.[0];
      const version = src && (src.startsWith('skills/') || src.startsWith('pi/extensions/'))
        ? resourceVersion(path.join(repo, src), fs.statSync(path.join(repo, src)).isDirectory()) : null;
      console.log(`${i.id}\t${i.label}${version ? `\t${version}` : ''}`);
    }
    return;
  }
  if (command === 'backups') {
    const batches = backupBatches();
    if (!batches.length) console.log(t('暂无备份', 'No backups yet'));
    for (const b of batches) console.log(`${b.id}\t${b.kind}\t${b.status}\t${b.entries.length} ${t('项', 'entries')}`);
    return;
  }
  let p;
  if (command === 'restore') {
    if (ids.length !== 1) throw new Error(t('restore 需要一个批次 ID', 'restore requires one batch ID'));
    p = restorePlan(loadBatch(ids[0]));
  } else if (command === 'install' || command === 'doctor') {
    if (!ids.length && command === 'install') {
      if (!process.stdin.isTTY || !process.stdout.isTTY) throw new Error(t('非交互安装必须指定组件 ID', 'Non-interactive installation requires component IDs'));
      return interactive('install', flags);
    }
    const items = ids.length ? [...new Set(ids)].map(id => {
      const item = catalog.find(i => i.id === id);
      if (!item) throw new Error(t(`未知组件 ${id}；使用 list 查看`, `Unknown component: ${id}; use list to see available IDs`));
      return item;
    }) : catalog;
    p = plan(items, flags.has('--link'));
  } else throw new Error(t(`未知命令 ${command}`, `Unknown command: ${command}`));
  show(p);
  if (p.errors.length) { process.exitCode = 1; return; }
  if (flags.has('--dry-run') || command === 'doctor') return;
  if (!p.actions.length) { console.log(t('无需变更', 'No changes needed')); return; }
  if (p.actions.some(a => a.conflict) && !flags.has('--replace')) throw new Error(t('存在冲突。请先比较文件；确需替换时添加 --replace（仍会备份）。', 'Conflicts detected. Compare files first; use --replace only if replacement is intended (backups still apply).'));
  const downgrade = p.actions.some(a => a.downgrade);
  if (downgrade && !process.stdin.isTTY) throw new Error(t('降级必须在终端输入 yes 确认；--yes 和 --replace 不能跳过。', 'Downgrades require typing yes in a terminal; --yes and --replace cannot bypass this.'));
  if (downgrade || !flags.has('--yes')) {
    if (!process.stdin.isTTY) throw new Error(t('非交互执行需要 --yes；请先 --dry-run', 'Non-interactive execution requires --yes; preview with --dry-run first'));
    if ((await ask(t('确认以上变更及风险？输入 yes 执行：', 'Accept the changes and risks above? Type yes to proceed: '))).trim() !== 'yes') { console.log(t('已取消', 'Cancelled')); return; }
  }
  execute(p.actions, command);
  console.log(t('请重启 Agent 或 /reload，并验证资源加载。Codex 片段需人工合并。', 'Restart the agent or /reload and verify resource loading. Merge the Codex snippet manually.'));
}
main().catch(e => { console.error(`${t('错误', 'Error')}: ${e.message}`); process.exitCode = 1; });

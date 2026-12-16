// End-to-end tests use private HOME directories and stub tools, never real Pi/network.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { componentTree, leafIds, toggle, treeRows } from '../installer-ui.mjs';

const cli = fileURLToPath(new URL('../install.mjs', import.meta.url));
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-kit-test-'));
let checks = 0;
function fixture() {
  const home = fs.mkdtempSync(path.join(root, 'home-'));
  const bin = path.join(home, 'bin'); fs.mkdirSync(bin);
  const put = (relative, text, mode = 0o600) => {
    const file = path.join(home, relative); fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, text, { mode }); return file;
  };
  put('bin/tmux', '#!/bin/sh\nexit 0\n', 0o700);
  put('bin/pi', `#!${process.execPath}
const fs = require('node:fs'), path = require('node:path');
fs.appendFileSync(path.join(process.env.HOME, 'calls'), JSON.stringify(process.argv.slice(2)) + '\\n');
const file = path.join(process.env.HOME, '.pi/agent/settings.json');
fs.mkdirSync(path.dirname(file), {recursive:true});
const value = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file)) : {};
value.packages = [...(value.packages || []), process.argv[3]];
fs.writeFileSync(file, JSON.stringify(value));
if (process.env.FAIL_PACKAGE === process.argv[3]) process.exit(7);
`, 0o700);
  const run = (args, status = 0, extra = {}) => {
    const env = { ...process.env, HOME: home, PATH: bin, ...extra };
    delete env.PI_CODING_AGENT_DIR;
    const r = spawnSync(process.execPath, [cli, ...args], { env, encoding: 'utf8' });
    assert.equal(r.status, status, `${args.join(' ')}\n${r.stdout}\n${r.stderr}`); checks++;
    return r.stdout + r.stderr;
  };
  const backups = () => {
    const dir = path.join(home, '.local/state/agent-kit/backups');
    return fs.existsSync(dir) ? fs.readdirSync(dir).filter(n => !n.startsWith('.')).sort() : [];
  };
  const manifest = id => JSON.parse(fs.readFileSync(path.join(home, '.local/state/agent-kit/backups', id, 'manifest.json')));
  return { home, put, run, backups, manifest };
}
try {
  {
    const f = fixture();
    const target = path.join(f.home, '.agents/skills/tmux');
    f.run(['install', 'tmux', '--yes']);
    assert.ok(fs.existsSync(path.join(target, 'SKILL.md')));
    assert.deepEqual(fs.readdirSync(target).sort(), fs.readdirSync(new URL('../skills/tmux', import.meta.url)).sort());
    const originalBatch = f.backups()[0];
    fs.writeFileSync(path.join(target, 'local-note'), 'preserve me');
    f.run(['restore', originalBatch, '--yes'], 1);
    assert.equal(fs.readFileSync(path.join(target, 'local-note'), 'utf8'), 'preserve me');
    fs.unlinkSync(path.join(target, 'local-note'));
    f.run(['install', 'tmux', '--link', '--yes'], 1);
    f.run(['install', 'tmux', '--link', '--replace', '--yes']);
    assert.ok(fs.lstatSync(target).isSymbolicLink());
    const batch = f.backups().at(-1);
    f.run(['restore', batch, '--yes']);
    assert.ok(fs.lstatSync(target).isDirectory());
    f.run(['install', 'tmux', '--link', '--replace', '--yes']);
    f.run(['install', 'tmux', '--replace', '--yes']);
    assert.ok(fs.lstatSync(target).isDirectory());
  }
  {
    const catalog = [
      { id: 'tmux', label: 'tmux' },
      { id: 'desktop-notify', label: 'notify', links: [['pi/extensions/desktop-notify.ts', 'target']] },
      ...['eva-themes', 'eva-light', 'pi-ui', 'pi-model', 'agents-pi', 'agents-codex', 'codex-snippet'].map(id => ({ id, label: id })),
      { id: 'pi-memory', label: 'memory', source: 'npm:pi-memory' },
    ];
    const root = componentTree(catalog, (_zh, en) => en), selected = new Set(), collapsed = new Set();
    assert.deepEqual(leafIds(root).sort(), catalog.map(i => i.id).sort(), 'every component appears exactly once');
    toggle(root.children[0], selected);
    assert.deepEqual([...selected], ['tmux']);
    assert.match(treeRows(root, collapsed, selected)[0].label, /\[-\]/);
    collapsed.add(root.children[1]);
    assert.equal(treeRows(root, collapsed, selected).some(r => r.node.id === 'pi-ui'), false);
    toggle(root, selected);
    assert.equal(selected.size, catalog.length, 'partial root selects even hidden descendants');
    assert.match(treeRows(root, collapsed, selected)[0].label, /\[✓\]/);
    toggle(root, selected);
    assert.equal(selected.size, 0, 'fully selected root clears every descendant');
    toggle(root.children[1], selected);
    assert.equal(selected.has('agents-codex'), false, 'group selection stays inside its subtree');
    assert.equal(selected.has('pi-memory'), true);
  }
  for (const extension of ['desktop-notify', 'network-check', 'cjk-bold-compat', 'process-fold', 'codex-fast', 'thinking-down', 'circled-numbers', 'pi-ade']) {
    const f = fixture();
    f.run(['install', extension, '--dry-run']);
    assert.deepEqual(f.backups(), []);
    f.run(['install', extension, '--yes']);
    const entry = extension === 'cjk-bold-compat' ? `${extension}/index.ts` : `${extension}.ts`;
    const target = path.join(f.home, `.pi/agent/extensions/${entry}`);
    assert.equal(fs.lstatSync(target).isSymbolicLink(), false);
    assert.deepEqual(fs.readFileSync(target), fs.readFileSync(new URL(`../pi/extensions/${entry}`, import.meta.url)));
    if (extension === 'cjk-bold-compat') {
      assert.deepEqual(fs.readFileSync(path.join(path.dirname(target), 'README.md')), fs.readFileSync(new URL('../pi/extensions/cjk-bold-compat/README.md', import.meta.url)));
    }
    f.run(['install', extension, '--yes']);
    assert.equal(f.backups().length, 1);
    f.run(['restore', f.backups()[0], '--yes']);
    assert.equal(fs.existsSync(target), false);
  }
  for (const link of [false, true]) {
    for (const declaration of ['npm:pi-better-render@0.6.0', { source: 'npm:pi-better-render@0.6.0', extensions: ['src/pi/index.ts'], skills: [], prompts: ['keep.md'] }]) {
      const f = fixture();
      const original = JSON.stringify({ secret: 'preserve-secret', packages: ['npm:pi-memory', declaration], hideThinkingBlock: false }) + '\n';
      const settings = f.put('.pi/agent/settings.json', original, 0o640);
      f.put('.pi/agent/npm/node_modules/pi-better-render/src/pi/index.ts', 'upstream entry');
      f.put('.pi/agent/npm/node_modules/pi-better-render/src/core/render/table.ts', 'upstream table');
      const target = path.join(f.home, '.pi/agent/extensions/table-borders');
      const args = ['install', 'table-borders', 'pi-ui', 'pi-better-render', ...(link ? ['--link'] : [])];
      assert.match(f.run(['list']), /table-borders/);
      const preview = f.run([...args, '--dry-run']);
      assert.doesNotMatch(preview, /preserve-secret/);
      assert.deepEqual(f.backups(), []);
      assert.equal(fs.existsSync(target), false);
      assert.equal(fs.readFileSync(settings, 'utf8'), original);
      f.run([...args, '--yes']);
      const batch = f.backups()[0];
      assert.equal(fs.lstatSync(target).isSymbolicLink(), link);
      for (const file of ['index.ts', 'loader.mjs', 'README.md']) {
        assert.deepEqual(fs.readFileSync(path.join(target, file)), fs.readFileSync(new URL(`../pi/extensions/table-borders/${file}`, import.meta.url)));
      }
      const installed = JSON.parse(fs.readFileSync(settings));
      assert.equal(installed.secret, 'preserve-secret');
      assert.equal(installed.hideThinkingBlock, true, 'preferences and renderer filter merge together');
      assert.deepEqual(installed.packages, ['npm:pi-memory', { ...(typeof declaration === 'string' ? { source: declaration } : declaration), extensions: [] }]);
      assert.equal(fs.existsSync(path.join(f.home, 'calls')), false, 'reuse the renderer without running pi install');
      assert.equal(fs.readFileSync(path.join(f.home, '.pi/agent/npm/node_modules/pi-better-render/src/core/render/table.ts'), 'utf8'), 'upstream table');
      assert.equal(f.manifest(batch).entries.filter(entry => entry.target === settings).length, 1);
      f.run([...args, '--yes']);
      assert.equal(f.backups().length, 1, 'patch installation is idempotent');
      f.run(['restore', batch, '--yes']);
      assert.equal(fs.existsSync(target), false);
      assert.equal(fs.readFileSync(settings, 'utf8'), original);
      assert.equal(fs.statSync(settings).mode & 0o777, 0o640);
    }
  }
  {
    const f = fixture();
    const settings = f.put('.pi/agent/settings.json', '{"packages":["npm:pi-better-render"]}\n');
    f.put('.pi/agent/npm/node_modules/pi-better-render/src/pi/index.ts', 'entry');
    f.put('.pi/agent/npm/node_modules/pi-better-render/src/core/render/table.ts', 'table');
    f.run(['install', 'table-borders', '--yes']);
    const installed = fs.readFileSync(settings, 'utf8');
    const target = path.join(f.home, '.pi/agent/extensions/table-borders');
    f.put('.pi/agent/extensions/table-borders/local-note', 'keep local changes');
    f.run(['install', 'table-borders', '--link', '--yes'], 1);
    f.run(['install', 'table-borders', '--link', '--replace', '--yes']);
    const switchBatch = f.backups().find(id => f.manifest(id).entries.some(entry => entry.before.type === 'directory'));
    assert.equal(fs.lstatSync(target).isSymbolicLink(), true);
    f.run(['restore', switchBatch, '--yes']);
    assert.equal(fs.lstatSync(target).isDirectory(), true);
    assert.equal(fs.readFileSync(path.join(target, 'local-note'), 'utf8'), 'keep local changes');
    assert.equal(fs.readFileSync(settings, 'utf8'), installed);
  }
  {
    const f = fixture();
    for (const args of [['doctor', 'table-borders'], ['install', 'table-borders', '--yes'], ['install', 'table-borders', 'pi-better-render', '--yes']]) {
      assert.match(f.run([...args, '--lang=en'], 1), /Install or repair pi-better-render first/);
    }
    assert.deepEqual(f.backups(), []);
    assert.equal(fs.existsSync(path.join(f.home, '.pi/agent/extensions/table-borders')), false);
    f.put('.pi/agent/settings.json', '{"packages":["npm:pi-better-render"]}');
    f.run(['install', 'table-borders', '--yes'], 1); // A declaration alone is not a usable cache.
    assert.deepEqual(f.backups(), []);
  }
  {
    const f = fixture();
    f.run(['install', 'tmux', 'eva-themes', '--dry-run']);
    assert.deepEqual(f.backups(), []);
    assert.equal(fs.existsSync(path.join(f.home, '.agents')), false);
    f.run(['install', 'tmux', 'eva-themes', 'eva-light', 'codex-snippet', '--yes']);
    const id = f.backups()[0];
    assert.equal(fs.existsSync(path.join(f.home, '.pi/agent/themes/eva-mist.json')), true);
    assert.equal(fs.lstatSync(path.join(f.home, '.agents/skills/tmux')).isDirectory(), true);
    assert.equal(fs.existsSync(path.join(f.home, '.codex/config.toml')), false);
    f.run(['install', 'tmux', 'eva-themes', 'eva-light', 'codex-snippet', '--yes']);
    assert.equal(f.backups().length, 1, 'idempotence creates no backup');
    f.run(['restore', id, '--dry-run']);
    assert.equal(f.backups().length, 1);
    f.run(['restore', id, '--yes']);
    assert.equal(fs.existsSync(path.join(f.home, '.agents/skills/tmux')), false);
    assert.equal(fs.existsSync(path.join(f.home, '.pi/agent/settings.json')), false);
    f.run(['backups']);
    const dir = path.join(f.home, '.local/state/agent-kit/backups', id);
    assert.equal(fs.statSync(dir).mode & 0o777, 0o700);
    assert.equal(fs.statSync(path.join(dir, 'manifest.json')).mode & 0o777, 0o600);
  }
  {
    const f = fixture();
    const original = '{\n  "secret": "keep", "packages": [{"source":"npm:pi-memory@1.2.3","extensions":[]}], "hideThinkingBlock": false\n}\n';
    const file = f.put('.pi/agent/settings.json', original, 0o640);
    f.run(['install', 'pi-ui', 'pi-memory', 'pi-web-access', '--yes']);
    const id = f.backups()[0], installed = JSON.parse(fs.readFileSync(file));
    assert.equal(installed.secret, 'keep');
    assert.deepEqual(installed.packages[0], { source: 'npm:pi-memory@1.2.3', extensions: [] });
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(f.home, 'calls'), 'utf8').trim()), ['install', 'npm:pi-web-access']);
    fs.writeFileSync(file, JSON.stringify({ ...installed, custom: true }));
    f.run(['restore', id, '--yes'], 1);
    assert.equal(JSON.parse(fs.readFileSync(file)).custom, true);
    f.run(['restore', id, '--yes', '--replace']);
    assert.equal(fs.readFileSync(file, 'utf8'), original);
    assert.equal(fs.statSync(file).mode & 0o777, 0o640);
    const recovery = f.backups().find(n => n !== id);
    f.run(['restore', recovery, '--yes']);
    assert.equal(JSON.parse(fs.readFileSync(file)).custom, true, 'restore itself is reversible');
  }
  {
    const f = fixture();
    const original = f.put('original', 'leave link target untouched');
    f.put('.codex/placeholder', '');
    const link = path.join(f.home, '.codex/AGENTS.md'); fs.symlinkSync(original, link);
    f.run(['install', 'agents-codex', '--yes'], 1);
    assert.deepEqual(f.backups(), []);
    f.run(['install', 'agents-codex', '--yes', '--replace']);
    assert.equal(fs.readFileSync(original, 'utf8'), 'leave link target untouched');
    f.run(['restore', f.backups()[0], '--yes']);
    assert.equal(fs.readlinkSync(link), original);
  }
  {
    const f = fixture();
    f.put('.pi/agent/settings.json', '{ invalid');
    f.run(['install', 'tmux', 'pi-ui', '--yes'], 1);
    assert.equal(fs.existsSync(path.join(f.home, '.agents')), false, 'preflight blocks all writes');
    assert.deepEqual(f.backups(), []);
  }
  {
    const f = fixture();
    f.run(['install', 'pi-ui', 'pi-memory', 'pi-web-access', '--yes'], 1, { FAIL_PACKAGE: 'npm:pi-memory' });
    const id = f.backups()[0], batch = f.manifest(id);
    assert.equal(batch.status, 'failed');
    assert.equal(batch.entries.at(-1).status, 'failed');
    assert.equal(fs.readFileSync(path.join(f.home, 'calls'), 'utf8').trim().split('\n').length, 1, 'stop after failure');
    f.run(['restore', id, '--yes']);
    assert.equal(fs.existsSync(path.join(f.home, '.pi/agent/settings.json')), false);
  }
  {
    const f = fixture();
    const target = f.put('settings.json', '{}');
    f.put('.pi/agent/placeholder', '');
    fs.symlinkSync(target, path.join(f.home, '.pi/agent/settings.json'));
    f.run(['install', 'pi-ui', '--yes', '--replace'], 1);
    assert.equal(fs.readFileSync(target, 'utf8'), '{}');
    const g = fixture();
    fs.mkdirSync(path.join(g.home, 'elsewhere'));
    fs.symlinkSync(path.join(g.home, 'elsewhere'), path.join(g.home, '.codex'));
    g.run(['install', 'codex-snippet', '--yes'], 1);
    assert.deepEqual(fs.readdirSync(path.join(g.home, 'elsewhere')), []);
  }
  {
    const f = fixture();
    const oldFile = f.put('.codex/skills/tmux/SKILL.md', 'existing', 0o640);
    const outside = f.put('original-skill/SKILL.md', 'linked content');
    const oldLink = path.join(f.home, '.pi/agent/skills/tmux');
    fs.mkdirSync(path.dirname(oldLink), { recursive: true });
    fs.symlinkSync(path.dirname(outside), oldLink);
    f.run(['install', 'tmux', '--dry-run']);
    f.run(['install', 'tmux', '--yes'], 1);
    assert.deepEqual(f.backups(), []);
    assert.equal(fs.readFileSync(oldFile, 'utf8'), 'existing');
    f.run(['install', 'tmux', '--replace', '--yes']);
    const batch = f.backups()[0];
    assert.equal(fs.existsSync(oldFile), false);
    assert.equal(fs.existsSync(oldLink), false);
    assert.equal(fs.readFileSync(outside, 'utf8'), 'linked content');
    assert.ok(fs.existsSync(path.join(f.home, '.agents/skills/tmux/SKILL.md')));
    f.run(['install', 'tmux', '--yes']);
    assert.equal(f.backups().length, 1);
    f.run(['restore', batch, '--yes']);
    assert.equal(fs.readFileSync(oldFile, 'utf8'), 'existing');
    assert.equal(fs.statSync(oldFile).mode & 0o777, 0o640);
    assert.equal(fs.readlinkSync(oldLink), path.dirname(outside));
    assert.equal(fs.existsSync(path.join(f.home, '.agents/skills/tmux')), false);
  }
  {
    const f = fixture();
    f.run(['install', 'unknown', '--yes'], 1);
    f.run(['install', 'eva-light', '--yes'], 1);
    f.run(['install', 'pi-ui', '--yes'], 1, { PATH: '' });
    f.run(['install', 'codex-snippet'], 1);
    assert.deepEqual(f.backups(), []);
  }
  {
    const f = fixture();
    f.run(['install', 'codex-snippet', '--yes']);
    const id = f.backups()[0], batch = f.manifest(id);
    delete batch.entries[0].after; batch.entries[0].status = 'pending';
    f.put(`.local/state/agent-kit/backups/${id}/manifest.json`, JSON.stringify(batch));
    f.run(['restore', id, '--yes'], 1);
    f.run(['restore', id, '--yes', '--replace']);
  }
  {
    const f = fixture();
    f.put('.local/state/agent-kit/backups/.lock', 'another process');
    f.run(['install', 'codex-snippet', '--yes'], 1);
    assert.equal(fs.existsSync(path.join(f.home, '.codex')), false, 'lock prevents mutation');
    const g = fixture();
    g.put('.local/state/agent-kit/backups', 'not a directory');
    g.run(['install', 'codex-snippet', '--yes'], 1);
    assert.equal(fs.existsSync(path.join(g.home, '.codex')), false, 'backup failure prevents mutation');
    const h = fixture();
    fs.mkdirSync(path.join(h.home, '.codex/AGENTS.md'), { recursive: true });
    h.run(['install', 'agents-codex', '--yes', '--replace'], 1);
    assert.equal(fs.statSync(path.join(h.home, '.codex/AGENTS.md')).isDirectory(), true);
  }
  {
    const f = fixture();
    const locale = { LC_ALL: '', LC_MESSAGES: '', LANG: '' };
    assert.match(f.run(['list'], 0, { ...locale, LANG: 'zh_CN.UTF-8' }), /共享 tmux Skill/);
    assert.match(f.run(['list'], 0, { ...locale, LANG: 'en_US.UTF-8', LC_MESSAGES: 'zh_TW.UTF-8' }), /共享 tmux Skill/);
    assert.match(f.run(['list'], 0, { ...locale, LANG: 'zh_CN.UTF-8', LC_MESSAGES: 'zh_TW.UTF-8', LC_ALL: 'C' }), /Shared tmux skill/);
    assert.match(f.run(['list'], 0, locale), /Shared tmux skill/);
    assert.match(f.run(['list'], 0, { ...locale, LANG: 'fr_FR.UTF-8' }), /Shared tmux skill/);
    assert.match(f.run(['--lang', 'en', 'list'], 0, { ...locale, LC_ALL: 'zh_CN.UTF-8' }), /Shared tmux skill/);
    assert.match(f.run(['list', '--lang=zh'], 0, { ...locale, LC_ALL: 'en_US.UTF-8' }), /共享 tmux Skill/);
    for (const language of ['en', 'zh']) {
      const flag = `--lang=${language}`;
      assert.match(f.run(['help', flag]), /--lang zh\|en/);
      const preview = f.run(['doctor', flag], 1); // table-borders requires a cached renderer.
      assert.match(preview, language === 'en' ? /Risk: third-party commands/ : /风险：第三方命令/);
      if (language === 'en') assert.doesNotMatch(preview, /\p{Script=Han}/u);
      assert.match(f.run(['install', 'unknown', flag], 1), language === 'en' ? /Error: Unknown component/ : /错误: 未知组件/);
    }
    assert.match(f.run(['install', 'codex-snippet', '--lang'], 1, locale), /--lang requires zh or en/);
    assert.match(f.run(['install', 'codex-snippet', '--lang=fr'], 1, locale), /--lang requires zh or en/);
    assert.deepEqual(f.backups(), [], 'locale selection and invalid options never write');
    assert.match(f.run(['install', 'codex-snippet', '--yes', '--lang', 'zh']), /完成：/);
    const id = f.backups()[0];
    assert.match(f.run(['restore', id, '--yes', '--lang', 'en']), /Completed: Restore/);
    assert.equal(fs.existsSync(path.join(f.home, '.codex/agent-kit-preferences.toml')), false, 'language does not affect backup compatibility');
  }
  // Version policy is exercised through the real CLI, with all writes isolated.
  for (const [id, relative, directory] of [
    ['tmux', '.agents/skills/tmux', true],
    ['skill-mentions', '.pi/agent/extensions/skill-mentions.ts', false],
    ['cjk-bold-compat', '.pi/agent/extensions/cjk-bold-compat/index.ts', false],
    ['table-borders', '.pi/agent/extensions/table-borders', true],
  ]) {
    for (const installed of [null, '0.0.99', '0.10.0', '1.0.0', 'broken']) {
      const f = fixture();
      if (id === 'table-borders') {
        f.put('.pi/agent/settings.json', '{"packages":["npm:pi-better-render"]}');
        f.put('.pi/agent/npm/node_modules/pi-better-render/src/pi/index.ts', 'entry');
        f.put('.pi/agent/npm/node_modules/pi-better-render/src/core/render/table.ts', 'table');
      }
      const marker = directory ? `${relative}/VERSION` : relative;
      if (directory) f.put(`${relative}/local-note`, 'local content');
      const original = directory ? (installed || 'unused') + '\n' : `${installed ? `// @version ${installed}\n` : ''}// local content\n`;
      if (!directory || installed) f.put(marker, original);
      if (id === 'cjk-bold-compat') f.put('.pi/agent/extensions/cjk-bold-compat/README.md', 'old companion');
      const args = ['install', id, '--lang=en'];
      const preview = f.run([...args, '--dry-run'], installed === 'broken' ? 1 : 0);
      assert.deepEqual(f.backups(), []);
      if (installed === 'broken') {
        assert.match(preview, /Invalid version format/);
        f.run([...args, '--yes', '--replace'], 1);
        assert.deepEqual(f.backups(), []);
        continue;
      }
      if (installed === '0.10.0' || installed === '1.0.0') {
        assert.match(preview, /WARNING: .* will downgrade/);
        assert.match(f.run([...args, '--yes', '--replace'], 1), /require typing yes in a terminal/);
        assert.deepEqual(f.backups(), []);
        assert.equal(fs.readFileSync(path.join(f.home, marker), 'utf8'), original);
        continue;
      }
      assert.match(preview, installed ? /upgrade/ : /unversioned/);
      f.run([...args, '--yes']); // Neither upgrade nor adoption needs --replace.
      const batch = f.backups()[0];
      if (id === 'cjk-bold-compat') assert.notEqual(fs.readFileSync(path.join(f.home, '.pi/agent/extensions/cjk-bold-compat/README.md'), 'utf8'), 'old companion');
      f.run([...args, '--yes']);
      assert.equal(f.backups().length, 1, 'same version and content is a no-op');
      f.run(['restore', batch, '--yes']);
      if (!directory || installed) assert.equal(fs.readFileSync(path.join(f.home, marker), 'utf8'), original);
      else assert.equal(fs.existsSync(path.join(f.home, marker)), false);
      if (directory) assert.equal(fs.readFileSync(path.join(f.home, relative, 'local-note'), 'utf8'), 'local content');
    }
  }
  {
    const f = fixture();
    const list = f.run(['list', '--lang=en']);
    assert.match(list, /skill-mentions\t[^\n]+\t0\.2\.0/);
    f.run(['install', 'skill-mentions', '--yes']);
    const target = path.join(f.home, '.pi/agent/extensions/skill-mentions.ts');
    fs.appendFileSync(target, '\n// local edit\n');
    f.run(['install', 'skill-mentions', '--yes'], 1);
    assert.equal(f.backups().length, 1, 'same-version local edits stay protected');
    f.run(['install', 'skill-mentions', '--yes', '--replace']);
  }
  console.log(`Installer checks passed (${checks} CLI invocations).`);
} finally { fs.rmSync(root, { recursive: true, force: true }); }

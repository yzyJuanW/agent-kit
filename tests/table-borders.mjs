import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import os from 'node:os';
import { createPatchedLoader, patchTableSource } from '../pi/extensions/table-borders/loader.mjs';

const hostRoot = process.env.PI_PACKAGE_ROOT || path.join(execFileSync('npm', ['root', '-g'], { encoding: 'utf8' }).trim(), '@earendil-works/pi-coding-agent');
const root = process.env.PI_BETTER_RENDER_ROOT || path.join(os.homedir(), '.pi/agent/npm/node_modules/pi-better-render');
const require = createRequire(path.join(hostRoot, 'package.json'));
const { createJiti } = require('jiti');
const tui = await import(pathToFileURL(require.resolve('@earendil-works/pi-tui')).href);
const host = await import(pathToFileURL(path.join(hostRoot, 'dist/index.js')).href);
const virtualModules = { '@earendil-works/pi-coding-agent': host, '@earendil-works/pi-tui': tui };
const digest = file => createHash('sha256').update(readFileSync(file)).digest('hex');
const upstreamFiles = ['src/core/render/table.ts', 'src/pi/index.ts', 'src/pi/rich-markdown.ts'].map(file => path.join(root, file));
const before = upstreamFiles.map(digest);
const source = readFileSync(upstreamFiles[0], 'utf8');
assert.throws(() => patchTableSource(source.replace('for (const row of rows)', 'for (let row of rows)')), /表格代码已变化/);
assert.throws(() => patchTableSource(source + source), /表格代码已变化/);

const patched = createPatchedLoader(createJiti, root, virtualModules);
const extension = await patched.loadExtension();
const native = createJiti(import.meta.url, { moduleCache: false, fsCache: false, virtualModules });
const { renderMarkdown: render } = await patched.loader.import(path.join(root, 'src/core/render/markdown.ts'));
const { renderMarkdown: renderOriginal } = await native.import(path.join(root, 'src/core/render/markdown.ts'));
const { plainStyle } = await patched.loader.import(path.join(root, 'src/core/style.ts'));
const { noMath } = await patched.loader.import(path.join(root, 'src/core/render/context.ts'));
const options = { style: plainStyle(), math: noMath, streaming: false };
const table = '| 方案 | 能做到什么 | 对你的适用性 |\n| --- | --- | --- |\n| 仅 VS Code 配置 | 显示进程、命令等信息 | 不够：等待输入时进程仍然运行 |\n| Pi 插件更新标题 / 进度 | 显示工作中、等输入等状态 | 最轻，但标题在窄栏里不可见 |\n| Pi 插件 + VS Code 插件 | 准确状态、集中列表、点击切换终端 | 最完整，但原生终端图标仍受 API 限制 |';
const separatorCount = lines => lines.filter(line => line.startsWith('├')).length;

for (const width of [120, 80, 46, 30, 22]) {
	for (const streaming of [false, true]) {
		const config = { ...options, streaming };
		const lines = render(table, width, config);
		assert.equal(separatorCount(lines), 3, 'one header separator and two record separators');
		assert.deepEqual(lines.filter(line => !line.startsWith('├')), renderOriginal(table, width, config).filter(line => !line.startsWith('├')), 'only record separators may change');
		assert.ok(lines.every(line => tui.visibleWidth(line) <= width), `overflow at width ${width}`);
		for (const line of lines.filter(line => line.startsWith('│'))) assert.equal([...line].filter(c => c === '│').length, 4);
		assert.equal(lines.filter(line => line.startsWith('╭')).length, 1);
		assert.equal(lines.filter(line => line.startsWith('╰')).length, 1);
	}
}
assert.deepEqual(render(table, 18, options), renderOriginal(table, 18, options), 'preserve upstream extremely narrow card fallback');
const single = '| A | B |\n| --- | --- |\n| 一 | 二 |';
assert.deepEqual(render(single, 40, options), renderOriginal(single, 40, options), 'single record needs no extra rule');
for (const text of [
	'普通正文 **加粗** 和 `code`。',
	'```text\n' + table + '\n```',
	'[example](https://example.com)\n\n> 引用\n\n- 列表',
]) assert.deepEqual(render(text, 46, options), renderOriginal(text, 46, options));
assert.equal(separatorCount(render('> ' + table.replaceAll('\n', '\n> '), 48, options).map(line => line.replace(/^▎ /, ''))), 3, 'nested tables use the same patched renderer');
for (let i = 0; i <= table.length; i++) {
	const lines = render(table.slice(0, i), 46, { ...options, streaming: true });
	assert.ok(lines.every(line => tui.visibleWidth(line) <= 46), `streaming overflow at ${i}`);
}
const actions = [];
const codeAndTable = table + '\n\n```js\nconst a = 1;\n```';
const output = render(codeAndTable, 80, options, actions);
assert.equal(actions.length, 1);
assert.match(output[actions[0].y], /Copy/, 'copy button geometry follows inserted table rules');
const colored = { ...options, style: { ...plainStyle(), key: 'colored', fg: (_color, text) => '\x1b[90m' + text + '\x1b[39m' } };
assert.ok(render(table, 46, colored).every(line => tui.visibleWidth(line) <= 46));

// Register exactly the original extension's hooks/commands, not a second renderer.
const registrations = factory => {
	const hooks = [], commands = [];
	factory({ on(name) { hooks.push(name); }, registerCommand(name) { commands.push(name); } });
	return { hooks, commands };
};
const originalExtension = await native.import(path.join(root, 'src/pi/index.ts'), { default: true });
assert.deepEqual(registrations(extension), registrations(originalExtension));
assert.deepEqual(upstreamFiles.map(digest), before, 'installed sources remain byte-for-byte unchanged');
console.log('PASS: row boundaries, CJK at 120/80/46/30/22 columns, streaming prefixes, ANSI, narrow fallback, nested tables, code isolation, copy geometry, unchanged lifecycle and upstream sources');

import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
const host = process.env.PI_PACKAGE_ROOT || path.join(execFileSync('npm', ['root', '-g'], { encoding: 'utf8' }).trim(), '@earendil-works/pi-coding-agent');
const require = createRequire(`${host}/package.json`);
const { createJiti } = require('jiti');
const tui = require.resolve('@earendil-works/pi-tui');
const jiti = createJiti(import.meta.url, { alias: { '@earendil-works/pi-tui': tui } });
const { default: extension, normalizeCjkBold: fix } = await jiti.import(fileURLToPath(new URL('../pi/extensions/cjk-bold-compat/index.ts', import.meta.url)));
const { Marked } = await import(pathToFileURL(tui).href);
const parser = new Marked({ gfm: true });
const bad = '**新版试用系统加速正常：**优先考虑升级到 24.04。';
const good = '**新版试用系统加速正常**：优先考虑升级到 24.04。';
assert.equal(fix(bad), good);
assert.equal(fix(`- ${bad}\n- **必须保留 22.04：**单独更新内核。`), `- ${good}\n- **必须保留 22.04**：单独更新内核。`);
assert.equal(fix(`# ${bad}`), `# ${good}`);
assert.equal(fix(`> ${bad}`), `> ${good}`);
assert.equal(fix(`${bad}\n\n${bad}`), `${good}\n\n${good}`);
for (const unchanged of [
  `\`${bad}\``, `\`\`${bad}\`\``, `\`\`\`md\n${bad}\n\`\`\``,
  `~~~md\n${bad}\n~~~`, `    ${bad}\n`, `\`\`\`\n${bad}`,
  `[${bad}](https://example.com)`, `![${bad}](image.png)`,
  `[label](https://example.com/${bad})`, `<div>\n${bad}\n</div>`,
  '\\*\\*标题：\\*\\*正文', '**English：**正文', '**标题：**',
  '**标题：** 正文', '**标题：**English', good,
  '$x^2$', '$$\nx^2\n$$', `$${bad}$`, `$$\n${bad}\n$$`, `\\(${bad}\\)`, `\\[${bad}\\]`,
]) assert.equal(fix(unchanged), unchanged, unchanged);
assert.equal(fix(`\`${bad}\` and ${bad}`), `\`${bad}\` and ${good}`);
// All streaming prefixes remain safe, and repeated application is idempotent.
for (let i = 0; i <= bad.length; i++) {
  const partial = bad.slice(0, i);
  assert.equal(fix(fix(partial)), fix(partial));
}
assert.equal(parser.lexer(bad)[0].tokens[0].type, 'text');
assert.equal(parser.lexer(fix(bad))[0].tokens[0].type, 'strong');
let transform, options;
extension({ registerMarkdownTransformer(fn, opts) { transform = fn; options = opts; } });
assert.deepEqual(options, { messageTypes: ['assistant'] });
assert.equal(transform(bad), good);
// Optional integration check against an installed pi-better-render checkout.
if (process.env.PI_BETTER_RENDER_ROOT) {
  const richLexer = await jiti.import(path.join(process.env.PI_BETTER_RENDER_ROOT, 'src/render/lexer.ts'));
  for (const streaming of [true, false]) {
    richLexer.clearLexCache();
    const tokens = richLexer.lex(fix(bad), streaming);
    assert.equal(tokens[0].tokens[0].type, 'strong');
  }
  console.log('PASS: pi-better-render streaming and final strong tokens');
}
console.log('PASS: CJK bold repair, lists/headings/quotes, protected code/links/HTML/escapes, streaming prefixes, idempotency, Marked strong token, assistant-only registration');

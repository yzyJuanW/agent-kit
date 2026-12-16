// Run: node tests/themes.mjs (requires globally installed Pi, or PI_PACKAGE_ROOT).
// Use Pi's real validator/resolver so OKHSL and variable references are tested too.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = process.env.PI_PACKAGE_ROOT || join(execFileSync('npm', ['root', '-g'], { encoding: 'utf8' }).trim(), '@earendil-works/pi-coding-agent');
const themeModule = name => import(pathToFileURL(join(root, 'dist/modes/interactive/theme', name)).href);
const { loadThemeFromPath, setThemeJsonValidator } = await themeModule('theme.js');
const { validateThemeJson } = await themeModule('theme-schema.js');
setThemeJsonValidator(validateThemeJson);

// WCAG sRGB contrast. These checks assume Eva's documented editor background,
// not an arbitrary terminal background (which a Pi theme cannot set).
function luminance({ r, g, b }) {
  return [r, g, b].map(v => v / 255)
    .map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
}
function contrast(a, b) {
  const x = luminance(a), y = luminance(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

for (const mode of ['dark', 'light', 'mist']) {
  const path = fileURLToPath(new URL(`../pi/themes/eva-${mode}.json`, import.meta.url));
  const json = JSON.parse(readFileSync(path, 'utf8'));
  const theme = loadThemeFromPath(path, 'truecolor');
  assert.equal(theme.name, `eva-${mode}`);
  assert.equal(theme.appearance, mode === 'dark' ? 'dark' : 'light');
  const c = theme.colors;
  const [r, g, b] = json.export.pageBg.slice(1).match(/../g).map(v => parseInt(v, 16));
  const page = { r, g, b };
  const backgrounds = { page, ...Object.fromEntries(Object.entries(c).filter(([key]) => key.endsWith('Bg'))) };
  const foregrounds = Object.keys(c).filter(key => key.startsWith('syntax') ||
    ['text', 'userMessageText', 'muted', 'mdHeading', 'mdLink', 'mdCode', 'mdCodeBlock'].includes(key));
  for (const fg of foregrounds) {
    for (const [bg, color] of Object.entries(backgrounds)) {
      const ratio = contrast(c[fg], color);
      assert.ok(ratio >= 4.5, `${theme.name}: ${fg}/${bg} contrast ${ratio.toFixed(2)} < 4.5`);
    }
  }
  for (const token of Object.keys(c).filter(key => /^thinking(Off|Minimal|Low|Medium|High|Xhigh|Max)$/.test(key))) {
    assert.ok(contrast(c[token], page) >= 3, `${theme.name}: ${token} border contrast < 3`);
  }
  console.log(`${theme.name}: schema, color resolution, text contrast and thinking borders passed`);
}

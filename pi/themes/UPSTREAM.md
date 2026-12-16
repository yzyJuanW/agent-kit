# Eva theme provenance / 来源与适配

- Upstream / 上游: [fisheva/Eva-Theme](https://github.com/fisheva/Eva-Theme)
- Reference revision / 参考版本: `ecea698`
- Sources / 来源: `VSCode/themes/Eva-Dark.json`, `VSCode/themes/Eva-Light.json`
- License / 许可: upstream `VSCode/LICENSE.txt`, reproduced below / 全文保留于下方。

Eva Mist is a custom Eva Light variant for the same `#EBEEF5` terminal background. It pairs blue prompts with gray-teal code blocks (`#DFEAE8`) in pi-better-render, which shares `toolPendingBg` with pending tools. The mappings below describe Eva Light and Eva Dark.

Eva Mist（柔和墨蓝）基于 Eva Light，沿用 `#EBEEF5` 终端背景。提问用雾蓝底，pi-better-render 代码块与执行中的工具共用灰青绿底（`toolPendingBg`，`#DFEAE8`）。下文配色映射针对 Eva Light 和 Eva Dark。

These are Pi adaptations, not full VS Code ports. Pi exposes one color per syntax role, so language-specific TextMate rules and font styles cannot be transferred one-to-one. Existing Pi message/tool backgrounds and status colors are retained.

这是 Pi 适配版，不是 VS Code 主题的完整移植。Pi 每类语法只有一个颜色，无法逐一移植各语言的 TextMate 规则和字体样式；保留现有 Pi 消息、工具背景及状态色。

| Pi role / 角色 | Eva reference / Eva 参考 |
| --- | --- |
| `syntaxKeyword` | `keyword.control` — magenta / 紫红 |
| `syntaxFunction` | `entity.name.function` — blue / 蓝 |
| `syntaxString` | `string` — green / 绿 |
| `syntaxNumber` | `constant.numeric` — orange / 橙 |
| `syntaxType`, `syntaxOperator` | `entity.name.type`, `keyword.operator` — cyan / 青 |
| `syntaxVariable`, `syntaxPunctuation` | editor foreground / 编辑器正文色 |
| `mdHeading` | `markup.heading` — rose / 玫瑰红 |
| `mdCode` | `textPreformat.foreground` — orange / 橙 |
| `mdQuoteBorder` | `textBlockQuote.border` — blue / 蓝 |

For readability, some source colors are mixed toward white (dark theme) or black (light theme), preserving their hue family. Comments use readable secondary text rather than Eva's faint comment colors. Unhighlighted code uses body text instead of making an entire code block green. Light-theme thinking borders are darkened while retaining Pi's level progression.

为保证可读性，部分上游颜色向白色（深色主题）或黑色（浅色主题）混合，保留原有色系。注释使用清晰的次要文字色，不照搬原版较淡的注释色。未高亮代码使用正文色，不再整块显示为绿色。浅色主题加深思考等级边框，保留 Pi 的等级渐变。

`node tests/themes.mjs` validates all three themes with the installed Pi schema and color resolver. Body/secondary text, syntax colors, headings, links and inline code must reach 4.5:1 against the reference page and message/tool/selection/search backgrounds; thinking borders must reach 3:1 against the reference page. This is not a claim that every UI token meets those thresholds.

`node tests/themes.mjs` 使用已安装 Pi 的 schema 和颜色解析器验证三个主题。正文、次要文字、语法色、标题、链接和行内代码在参考页面及消息、工具、选中、搜索背景上的对比度须达到 4.5:1；思考边框在参考页面上须达到 3:1。这不代表所有 UI 颜色均达到这些阈值。

**Terminal background / 终端背景:** Pi themes do not set the terminal's global background. Use `#282C34` for Eva Dark and `#EBEEF5` for Eva Light; these are also the HTML export page backgrounds. Other terminal backgrounds and 256-color approximation may change actual contrast. Visual verification is still needed.

Pi 主题不设置终端全局背景。Eva Dark 建议配合 `#282C34`，Eva Light 配合 `#EBEEF5`，与 HTML 导出页面背景一致。其他终端背景及 256 色近似会影响实际对比度，仍需目视确认。

## Upstream license

The MIT License (MIT)

Copyright (c) 2017 Justin Lu

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

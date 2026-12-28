# Process folding experiment / 过程折叠实验

## 中文

纯 Pi 扩展，使用公开显示接口，不修改 Pi 核心、工具执行、模型上下文或会话消息。已在本机 Pi 1.8.0 上实验验证；可通过安装器菜单选择 `process-fold`，或运行：

```bash
node install.mjs install process-fold
```

安装后执行 `/reload`。也可以先显式加载试用：

```bash
# 在仓库根目录启动；仅加载不写配置，修改模式/行数时保存插件全局偏好。
pi -e ./pi/extensions/process-fold.ts
```

试用满意后可通过上述安装命令持久安装。不要同时通过全局目录和 `-e` 重复加载。安装器不会自动修改 pi-open-tui 的配置，共用前请按下文关闭其思考预览。

- `/process` 或 `Alt+O`（macOS 为 Option+O）：打开同一个 Pi 原生风格的底部设置菜单，选择显示模式和折叠行数。仅打开／关闭不改变状态或保存偏好；没有过程组或处于仅回答模式时也可打开。macOS 终端需能将 Option 作为 Alt 发送。上下键选择项目，Enter/空格切换值，即时生效，Esc 关闭（不撤销已生效的选择）；菜单提供常用行数，也保留通过命令设置的当前自定义值。
- `/process fold`：默认折叠模式，每组最多 3 行内容（包含标题；Pi 另外保留组前空行）。
- `/process lines 5`：设置折叠内容行数，正整数；窄终端也按实际终端行数限制。
- `/process answers`：隐藏思考和工具过程，仅显示普通正文；工具失败仍保留一行提示。Pi 原生工作指示和确认对话框不受影响。
- `/process full`：展示所有过程组的思考、调用参数和文本结果。
- `/process toggle` 或 `/process toggle 2`：切换最近一组或指定编号组的展开状态。
- 全屏模式点击过程组标题即可展开／收起，执行中的工具也可点击；标题始终保留。正文点击不切换，拖选和滚轮仍交给 Pi。普通终端模式由终端接管鼠标，单组展开／收起请使用 `/process toggle [组号]`，全局显示设置可用 `Alt+O` 打开。
- 折叠模式遵循保存的行数；完整模式默认展开，也允许临时收起单组。原生工具展开快捷键仍有效，显式设置过的单组状态优先。通过菜单或命令选择模式会清除单组临时状态，重新应用该模式默认值；单组点击和 `toggle` 不改变全局模式或保存的行数。仅回答模式隐藏正常组标题，只保留失败提示。

显示模式和折叠行数会自动保存到当前 Agent 配置目录的 `process-fold.json`，默认是 `~/.pi/agent/process-fold.json`；不修改 Pi 原生 `settings.json`。重载、切换会话、重新打开 Pi 都会读取保存的偏好，使用同一配置目录的不同项目共用。`--agent-dir` 指定的配置目录相互独立。首次没有文件时仍默认折叠三行。

单组展开状态不保存。已经打开的其他 Pi 进程不会实时同步，需重载或重新打开；多个实例修改偏好时，以最后一次保存的整组设置为准。读取失败会警告并使用默认值；保存失败会报错，改动仍在当前会话生效，但不会成为下次启动的偏好。保存通过临时文件加重命名完成，避免读到写入一半的 JSON。

普通正文结束当前组；工具结果和模型请求边界不拆组。插件不猜测哪些正文属于“过程旁白”，所以“仅回答”仍会保留这类正文。

### 与 pi-open-tui 共用

关闭 pi-open-tui 的“思考预览”，让过程折叠插件独占思考显示；保留其编辑器、状态栏和其他配置。不需要修改任何 Pi 或第三方插件源码。在当前 Agent 目录的 `open-tui.json` 中，将现有 `thinkingPeek.lines` 改为 `0`（不要用下面片段覆盖整个文件），然后 `/reload`：

```json
{ "thinkingPeek": { "lines": 0 } }
```

原因：pi-open-tui 的预览会恢复／替换原生 `Thinking...` 标签，而本插件隐藏原生思考正文，两个功能同时开启会出现重复占位符或点击后空白。Pi 1.8.0 中，全局目录自动发现的本插件先于包渲染器加载；已验证这种安装方式与 pi-open-tui 0.4.9 的紧凑工具视图共用，不必关闭其工具视图。自定义加载顺序或其他接管思考标签／工具渲染的插件仍需单独验证。

折叠思考预览通过 Pi 原生 Markdown 解析，隐藏其代码围栏和深层标题前缀，再去除 ANSI 样式，得到纯文本；代码中的字面 `#` 等内容仍保留。展开思考保留原生 Markdown 的加粗、列表和代码样式。不同思考块分别渲染，不拼接 Markdown 标记。未闭合或非法 Markdown 遵循原生解析结果，流式过程中仍可能短暂看到字面标记。工具参数和结果保持文本形式。

### 已知限制

- 一个组借用其第一个工具的位置显示，其余工具组件输出零行。尚无工具时，最新的纯思考组显示在输入框上方；后续出现工具后移到第一个工具位置。历史中较早的纯思考组没有显示锚点，当前原型不提供这些组的展开视图，原始记录不变。
- 无缝隐藏原生思考块依赖 Pi 的 `hideThinkingBlock: true`（本机已有此设置）。思考可见时，插件能隐藏文字，但 Pi 仍可能保留空行；插件不会写入这个设置。
- Pi 独立绘制图片，插件无法仅靠工具文本渲染器隐藏图片。这不是严格的“所有媒体均仅回答”模式。
- 展开视图为 Markdown 思考、参数和文本结果，非原生富工具卡片：图片仅以类型占位符标记，专用 diff、交互工具卡片等渲染会被替换。确认框等通过 `ctx.ui` 创建的独立交互不变。
- 统计顶层工具调用；例如 codemode 内部的嵌套工具不会单独计数。未对很长历史、大体积输出或与其他显示插件的所有组合进行完整验证。

### 检查

```bash
node tests/process-fold.mjs
python3 tests/process-fold-pty.py
```

需要本机 Pi、Node.js、Python 3 和 tmux。组件测试覆盖 `Alt+O` 打开设置、仅打开／关闭不改变状态或写偏好、仅回答模式／无组时可打开，以及通过菜单选择模式清除历史组和执行中组的临时展开状态；还覆盖标题点击、执行中展开、完整模式临时收起、正文点击不切换、纯思考 widget、Markdown 加粗／列表／代码和预览清理。还检查偏好持久化、配置目录隔离、无效配置与保存失败提示、重载初始化顺序、原生设置菜单的键盘操作与即时生效，以及实际 Pi 组件的零行隐藏、物理行数限制、分组、展开、仅回答、错误提示、分支恢复及原始消息不变。PTY 测试使用临时配置和私有 tmux server，验证全屏/普通终端的历史显示、真实 `Alt+O` 输入打开设置、Esc 关闭不改偏好，以及重载和启动新 Pi 进程后的偏好恢复；通过本地 HTTP SSE 桩服务测试实时思考、两次真实 read 调用和最终回答，不访问外部模型服务。全屏鼠标测试发送真实 SGR 鼠标按下／释放序列。若本机安装 pi-open-tui，还会在临时配置中按真实安装优先级加载两个插件，关闭其思考预览但启用紧凑工具视图，验证流式调用、点击、仅回答、重载及模型上下文；未安装则明确跳过该组合。可通过 `PI_OPEN_TUI_ROOT` 指向安装目录。退出后清理临时环境，不触碰用户会话。

## English

Experimental, public-API-only Pi extension, tested locally with Pi 1.8.0. It changes rendering, not tools, model context, session messages, or Pi's native settings.json. Plugin display preferences are saved separately. Select `process-fold` in the installer or run `node install.mjs install process-fold`, then `/reload`. For a temporary trial from the repository root, run `pi -e ./pi/extensions/process-fold.ts`; exit to stop using it. Do not load it with `-e` while also installed globally. The installer does not change pi-open-tui settings; disable its thinking preview as described below before using both.

Run `/process` without arguments or press `Alt+O` (Option+O on macOS) to open the same native Pi-style settings menu for display mode and folded line count. Opening/closing alone does not change state or save preferences; it also works in answers mode and without any groups. Use up/down to select, Enter/Space to cycle values, and Escape to close. Changes apply immediately; Escape does not undo them. The line menu includes common presets and the current custom value. Shortcut commands remain available: `/process fold` (default, three content lines plus Pi's blank separator), `/process lines N` (positive physical line limit), `/process answers` (ordinary prose plus one-line tool failure warnings), `/process full` (thinking, arguments, text results), and `/process toggle [group number]`. Mode and line count automatically persist in process-fold.json under the active agent directory (normally ~/.pi/agent), and survive reloads, session replacement and new Pi processes. Different projects using the same agent directory share preferences; --agent-dir profiles are isolated. No file is written until a mode/line change. Per-group expansion stays temporary. Already-running instances need reload/restart; the last saved pair of settings wins. Invalid/unreadable files warn and use defaults; failed saves report the path and apply only in the current session. Saves use a temporary file plus atomic rename. In fullscreen, click a persistent group header to expand/collapse the entire group, including while tools are running. Body clicks do not toggle; drags and wheels remain available to Pi. macOS terminals must send Option as Alt. Regular mode uses `/process toggle [number]` for per-group expansion because the terminal owns mouse input; `Alt+O` opens global display settings instead. There is no Alt+Shift+O binding. Full mode starts expanded but permits temporary per-group collapse. Native tool expansion works unless a group has an explicit override. Selecting a mode through the menu/command clears temporary overrides and reapplies mode defaults. Clicking/toggling never saves or changes the global mode/line count. Answers mode hides normal group headers and retains one-line failure warnings. Ordinary prose ends a group; tool results and model turn boundaries do not. Prose commentary remains visible even in answers mode. Native working indicators and independent UI confirmations are unchanged.

When using pi-open-tui, set `thinkingPeek.lines` to `0` in the active agent directory's `open-tui.json`, preserving the rest of that file, then `/reload`. No Pi or third-party source changes are needed. Its thinking preview otherwise restores/replaces native labels while this plugin hides native thinking, producing duplicate placeholders or blank expansion. Pi 1.8.0 loads the auto-discovered global extension before package renderers; this setup is tested with pi-open-tui 0.4.9's compact tool view still enabled. Other loading orders/rendering plugins need separate verification.

Folded thinking uses Pi's Markdown parser with code-fence decorations, deep-heading prefixes and ANSI styles removed for a plain preview; literal hashes inside code remain intact. Expanded thinking retains bold, lists and code. Each thought block renders separately, avoiding concatenated Markdown delimiters. Unfinished/invalid Markdown follows Pi's native parsing and may briefly expose literal markers during streaming. Tool arguments/results remain text.

Limitations: groups use their first tool as an anchor. The latest tool-less thinking group uses an editor widget; earlier tool-less groups have no expansion view in this prototype. Seamless native thinking removal requires `hideThinkingBlock: true`; otherwise empty separators may remain. Pi independently draws inline images, so these may still appear. Expanded groups show Markdown thinking and text/arguments, replacing rich tool cards, specialized diffs and tool-renderer interactions. Counts include top-level tools only, not nested codemode calls. Very large histories/outputs and all combinations with other display extensions are not fully verified.

Run the two checks above. They require installed Pi, Node.js, Python 3 and tmux, use private temporary configuration/servers, and never call external model services. Coverage includes preference persistence, profile isolation, invalid data and save failures, pre-session-start rendering during reload, real Pi components, both TUI modes for history and reload/fresh-process restoration, and live SSE thinking with two actual read calls through a loopback stub, including preservation of tool results in model context. Component tests cover Alt+O opening settings, no changes or saves on open/Escape, availability in answers mode and without groups, and mode selection clearing temporary overrides on older and running groups, plus running/header-only mouse toggles, temporary full-mode collapse, the latest tool-less widget and Markdown styles/preview cleanup. PTY tests send actual Alt+O input to open settings and Escape to close without changing preferences in both TUI modes; fullscreen tests also send actual SGR mouse events. If pi-open-tui is installed, a private-profile combination test also checks its compact tool view, streaming, clicking, answers-only display and reload with thinking peek disabled; otherwise it explicitly skips that variant. Set `PI_OPEN_TUI_ROOT` to override its installation directory.

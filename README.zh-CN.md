# My Agent Kit

[English](README.md) | 中文

个人 Agent 配置集：供 Pi、Codex 等工具跨项目使用的通用规范、脱敏配置、Skills、Pi 扩展和主题。内容按个人工作流维护，复用前请调整环境相关设置。

安装、同步和具体操作见[安装与使用指南](docs/guide.zh-CN.md)。可运行 `node install.mjs` 打开[交互式安装器](docs/installer.zh-CN.md)主菜单，使用树状多选安装组件、检查环境或查看备份与恢复；安装前检测冲突并备份（macOS/Linux，Node.js 20+）。交互安装遇到文件冲突时，可选择先备份再替换，默认不覆盖。本地 Skills、扩展、主题和 AGENTS.md 默认复制；可在菜单选择软链接，或使用 `--link`。同一入口支持中英文，使用 `--lang zh` 或 `--lang en` 指定语言，默认跟随系统 locale。仅在明确执行安装时修改用户级资源，不复制整个 Agent 用户目录或上游插件仓库。

本地 Skill 与 Pi 扩展现有独立版本号，可用 `node install.mjs list` 查看；升级直接允许覆盖，无版本目标提示后覆盖，降级警告并要求在终端输入 `yes`（不能用 `--yes` 绕过），所有修改仍先备份。同版本内容不同仍保留冲突保护。初始版本的 Git 依据与维护规则见[版本管理](docs/versions.zh-CN.md)。

## 配置

- [AGENTS.md](AGENTS.md)：跨项目通用行为规范，不是本仓库的开发说明。
- [pi/settings.json](pi/settings.json)：Pi 个人偏好与第三方包声明；第三方插件由 Pi 安装管理。
- [pi/keybindings.json](pi/keybindings.json)：Pi 快捷键配置，需手动合并到用户配置；`Alt+=` 上调思考强度，配合下方扩展用 `Alt+-` 下调，解除原 `Shift+Tab` 绑定。
- [codex/config.toml.example](codex/config.toml.example)：人工挑选的 Codex 配置偏好，不是完整配置备份。

不保存认证、密钥、会话、缓存、数据库、终端捕获、设备标识或机器专属项目配置；提交前仍需检查差异。

## Skills

Skills 位于 [skills/](skills)，每个 Skill 由 `SKILL.md` 描述使用方式。

- [tmux](skills/tmux)：通过本地 tmux pane 操作交互式终端，包括用户已建立的 SSH 连接。基于 mitsuhiko/agent-stuff 改写，见[来源与许可](skills/tmux/UPSTREAM.md)。
- [source-compass](skills/source-compass/README.md)：逐节点阅读源码，支持切换视图和跨会话恢复。**生成或更新交互式 HTML 图必须另行安装 `archify` Skill**；文字导读和文本简图无需安装。

## Pi 扩展

- [Pi ADE](https://github.com/yzyJuanW/vscode-kit/blob/main/extensions/pi-ade/README.zh-CN.md)：在 VS Code 的 Agents 侧栏和状态栏跟踪本窗口集成终端里的本机 Pi。用 `node install.mjs install pi-ade` 安装 Pi 端，另装 VSIX；安装、限制与撤销见扩展说明。

扩展位于 [pi/extensions/](pi/extensions)。

- [tmux-pick.ts](pi/extensions/tmux-pick.ts)：用 `/tmux-pick` 在本地多选 pane，将目标附加到下一条消息；选择过程不调用模型。
- [skill-mentions.ts](pi/extensions/skill-mentions.ts)：在输入中补全 `$skill`；单个引用使用 Pi 原生 Skill 展开，多个 Skill 按引用顺序加载并去重。
- [codex-usage.ts](pi/extensions/codex-usage.ts)：使用 `openai-codex` 时，在状态栏显示 5 小时和每周剩余额度及重置时间。每次回答结束后自动刷新，手动取消时跳过。`/codex-usage-hide` 暂时隐藏并暂停自动查询；`/codex-usage-refresh` 立即刷新并恢复显示。隐藏状态不持久化，重载或切换会话后恢复默认显示。

- [desktop-notify.ts](pi/extensions/desktop-notify.ts)：本机 macOS/Linux 无声桌面通知；交互式运行超过 10 秒并完全结束后提醒，手动取消不提醒。正文优先显示最后回复的 `RECAP`，否则显示本轮请求，最多 160 字；这些内容可能出现在锁屏上。用 `/notify-test` 测试通知；[安装与要求](docs/guide.zh-CN.md#桌面完成通知)。

- [sudo-terminal.ts](pi/extensions/sudo-terminal.ts)：提供 `sudo_terminal` 工具，经本人确认后在本地交互式终端执行 sudo；密码直接交给 sudo，不进入聊天。输出仅在终端显示，模型只收到退出状态。不支持远程 SSH sudo。

- [network-check.ts](pi/extensions/network-check.ts)：每次交互式提交前检查当前模型服务的连通性；2 秒超时或连接失败时，可重试、本次跳过或取消并恢复输入，不自动重发。覆盖所有提供方，不检查鉴权或服务健康；[安装与限制](docs/guide.zh-CN.md#发送前网络检查)。

- [cjk-bold-compat](pi/extensions/cjk-bold-compat)：修复 pi-better-render 中 `**标题：**正文` 的中文加粗显示，仅处理助手正文的显示副本，不改原始消息或模型上下文。运行 `node install.mjs install cjk-bold-compat` 后 `/reload`；需要 Pi 的 `registerMarkdownTransformer` 接口，范围与限制见插件说明。
- [circled-numbers](pi/extensions/circled-numbers.ts)：将助手回复中独立的 ⓪–⑳ 显示为 `(0)`–`(20)`，避免字符被截断。也支持紧邻汉字、常用中文标点或强调标记的编号，包含代码块，复制代码时可能带入替换结果。运行 `node install.mjs install circled-numbers` 后 `/reload`。

- [table-borders](pi/extensions/table-borders)（本机实验）：通过内存补丁为 pi-better-render 的正文记录增加横线，保留竖线与单元格换行，不改上游安装文件。先安装 pi-better-render，再运行 `node install.mjs install table-borders`；安装器会备份并关闭原包直接入口，由补丁代为加载，随后 `/reload`。试用、撤销与限制见插件说明。

- [process-fold.ts](pi/extensions/process-fold.ts)（实验）：将连续思考与顶层工具调用折叠为默认三行的过程组，`/process` 打开原生风格设置菜单，选择模式与折叠行数；全屏点击组标题展开／收起，展开思考支持 Markdown，也保留展开和仅回答快捷命令。与 pi-open-tui 共用时需关闭它的思考预览。模式与行数自动保存为全局偏好，重载和新开的 Pi 会沿用。运行 `node install.mjs install process-fold` 安装后 `/reload`；[试用与限制](docs/process-fold.md)。

- [codex-fast.ts](pi/extensions/codex-fast.ts)：用 `/fast on|off|status` 切换当前会话的 Codex Fast 请求，仅向 `openai-codex` 请求添加 `service_tier: "priority"`，不改变模型或思考强度。默认关闭，新会话或 `/reload` 后重置；`requested` 仅表示已请求，不保证服务端加速，可能更快消耗订阅额度。运行 `node install.mjs install codex-fast` 安装，再在 Pi 中执行 `/reload` 和 `/fast on`。

- [thinking-down.ts](pi/extensions/thinking-down.ts)：`Alt+-` 降低一档思考强度，最低档循环到最高档，自动适配当前模型支持的档位。运行 `node install.mjs install thinking-down`，并按[指南](docs/guide.zh-CN.md#思考强度快捷键)合并上调快捷键后 `/reload`。

## 主题

主题位于 [pi/themes/](pi/themes)，以 Pi 内置主题为基础，按 [Eva Theme](https://github.com/fisheva/Eva-Theme) 的语法配色适配，并调整文字对比度，并非完整移植。颜色映射、终端背景要求和许可见[来源与适配](pi/themes/UPSTREAM.md)。

- [eva-light.json](pi/themes/eva-light.json)：浅色主题，默认使用。
- [eva-mist.json](pi/themes/eva-mist.json)：柔和墨蓝浅色主题，雾蓝提问底色、灰青绿代码底色（pi-better-render）。
- [eva-dark.json](pi/themes/eva-dark.json)：深色主题。

## 验证

- Pi ADE（macOS/Linux，需支持 TypeScript 类型擦除的 Node.js）：运行 `node --test tests/pi-ade.mjs` 检查出站元数据和隐私，运行 `bash tests/pi-ade-typecheck.sh` 检查 Pi 端类型（非 npm 全局安装时设置 `PI_PACKAGE_ROOT`）。运行 `PI_ADE_VSCODE_ROOT=/绝对路径/vscode-kit node --test tests/pi-ade/communication.mjs` 加载真实接收端（默认同级 `vscode-kit`），验证终端隔离、重连和快照兼容性。记录两仓版本。VS Code 端的类型、界面和 VSIX 验证在 `vscode-kit` 中运行。先升级 VS Code 扩展，再升级 Pi 端；新接收端仍接受旧 `pid/id/cwd/phase/since` 快照。界面跟随 Code 语言。每窗口首次显示 Agents 前仅状态栏提醒，之后活动栏角标也跟随等待与未读总数更新。

- `node tests/cjk-bold-compat.mjs`：验证中文加粗修复、受保护内容、流式前缀与幂等性；需要全局 Pi 或 `PI_PACKAGE_ROOT`。设置 `PI_BETTER_RENDER_ROOT` 可额外验证 pi-better-render 集成。

- `node tests/table-borders.mjs`、`python3 tests/table-borders-pty.py`：验证表格行分隔、中文折行、流式前缀、复制按钮位置，以及实际 Pi 两种终端模式下的宽度切换、重载与加粗补丁共存；需要本机 npm Pi、pi-better-render，PTY 检查另需 Python 3 和 tmux，不请求外部模型。

- `node tests/process-fold.mjs`、`python3 tests/process-fold-pty.py`：验证实验性过程折叠插件，包括实际 Pi 组件、两种终端模式和本地 SSE 桩服务的实时调用；不访问外部模型，需要本机 Pi、Node.js、Python 3 和 tmux。

- `node tests/themes.mjs`：使用已安装 Pi 验证主题格式、颜色解析、文字对比度及思考等级边框；需要全局安装 Pi，或设置 `PI_PACKAGE_ROOT`。

- `node tests/network-check.mjs`：验证放行、拦截、重试、跳过、输入保留，以及本地 HTTP 探测和超时；不调用外部服务，需要支持 TypeScript 类型擦除的 Node.js。

- `node tests/desktop-notify.mjs`：模拟两种系统，验证通知参数、耗时阈值、取消与错误提示；需要支持 TypeScript 类型擦除的 Node.js，不发送真实通知。

- `node tests/codex-fast.mjs`：离线验证 Fast 指令、请求参数、提供商隔离和会话重置；需要支持 TypeScript 类型擦除的 Node.js，不调用外部模型。

- `node tests/thinking-down.mjs`：验证快捷键配置、反向循环、模型档位适配及不支持思考的模型；需要全局 Pi 或 `PI_PACKAGE_ROOT`，不调用外部模型。

- `node tests/install.mjs`：在隔离 HOME 中验证安装、备份和恢复，不访问网络或真实全局配置。
- `python3 tests/install-ui-pty.py`：通过伪终端验证菜单、树状选择、返回和安装/恢复流程，需要 Python 3，同样使用隔离 HOME。

- `bash tests/tmux-smoke.sh`：验证 tmux 输入、完成标记和输出捕获。
- `node tests/tmux-pick.mjs`：验证 tmux 多选器，需要全局安装 Pi。
- `node tests/codex-usage.mjs`：验证额度显示指令与并发请求，不访问网络；需要支持 TypeScript 类型擦除的 Node.js。

测试使用私有 tmux server，不触碰用户现有会话。覆盖范围和交互验证要求见[验证说明](docs/guide.zh-CN.md#验证)。

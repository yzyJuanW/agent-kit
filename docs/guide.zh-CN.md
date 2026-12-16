# 安装与使用指南

[English](guide.md) | 中文 · [返回首页](../README.zh-CN.md)

本文集中记录安装、同步、使用细节和验证方法。所有 shell 命令均从仓库根目录执行。自有扩展以单文件安装，目前没有 npm 发布或同步框架。

## 目录

- [安装与同步](#安装与同步)
- [tmux 使用](#tmux-使用)
- [验证](#验证)

## 安装与同步

推荐使用[交互式安装器](installer.zh-CN.md)：在仓库根目录运行 `node install.mjs install`，选择组件、预览风险并备份后执行。支持 macOS/Linux、Node.js 20+；`node install.mjs doctor` 只读检查，`node install.mjs backups` 查看恢复批次。

以下保留手动安装步骤，由用户按需执行。先进入本仓库根目录：

```bash
REPO=$(pwd -P)
mkdir -p "$HOME/.agents/skills"
ln -s "$REPO/skills/tmux" "$HOME/.agents/skills/tmux"
```

若目标已经存在，先检查并处理冲突；不要用强制覆盖。Pi 支持公共目录 `~/.agents/skills`；在 Codex 中也检查该 Skill 是否被发现及是否被禁用。如果当前 Codex 版本未发现公共目录，可改用 `~/.codex/skills/tmux` 软链接，而不是复制文件；避免重复安装同名 Skill。安装后重启 Agent，确认可找到并加载 tmux Skill。

### 通用规范

要让 Pi 和 Codex 共享根目录 `AGENTS.md`，先比较并备份现有的 `~/.pi/agent/AGENTS.md` 和 `~/.codex/AGENTS.md`，合并仍需要的差异。然后可将这两个文件分别换成指向本仓库 `AGENTS.md` 的软链接。

这会影响所有项目，且以后修改仓库文件会立即影响全局规范；不希望这样时，选择人工同步。安装器中的 `agents-pi` 和 `agents-codex` 均默认不选；已有文件冲突需显式允许替换，并先备份。

### Pi

将 `pi/settings.json` 中需要的键合并到 `~/.pi/agent/settings.json`，保留已有的其他设置和包声明。执行 `pi update --extensions` 安装/协调配置中的包，并重启检查加载结果。

不要把全局 settings 文件软链接到本仓库：Pi 会向其写入设备和更新状态。这里保存的是配置输入，不是运行状态。包暂未锁版本；需要复现特定版本时再固定实际验证过的版本。模型名称及 provider 必须在目标机器可用；认证单独配置。

#### 思考强度快捷键

运行 `node install.mjs install thinking-down` 安装反向切换扩展。将 [pi/keybindings.json](../pi/keybindings.json) 中需要的键手动合并到 `~/.pi/agent/keybindings.json`，保留其他已有绑定；安装器只安装扩展，不修改快捷键文件。仅需双向思考切换时，合并：

```json
{
  "app.thinking.cycle": "alt+="
}
```

执行 `/reload` 后，`Alt+=` 使用 Pi 原生功能上调一档，`Alt+-` 通过扩展下调一档，两个方向均循环并遵循当前模型支持的档位。上面的配置替换默认的 `Shift+Tab`，不需要另外解绑；加号所在键直接按 `Alt+=`，无需 Shift。不支持思考的模型会提示无法调整。

完整配置还禁用了外部编辑器快捷键与全屏搜索的“下一个匹配”快捷键，并将恢复排队消息改为 `Alt+Q`；这些是独立偏好，可按需选择。通过 `/hotkeys` 查看绑定，并在实际终端人工验证两向切换和循环。

#### VS Code Agents 侧栏

运行 `node install.mjs install pi-ade` 安装 Pi 端，另行安装 VS Code 扩展。两端安装、打包、验收和撤销见 [Pi ADE](https://github.com/yzyJuanW/vscode-kit/blob/main/extensions/pi-ade/README.zh-CN.md)。仅支持本机 macOS/Linux 集成终端。

#### VS Code 终端光标闪烁

`pi/settings.json` 中的 `showHardwareCursor: true` 让 Pi 使用终端原生光标，而不是自己绘制的静态光标。在 VS Code 中，还需将以下设置合并到用户 `settings.json`（通过命令面板「Preferences: Open User Settings (JSON)」打开），保留其他已有配置：

```json
{
  "terminal.integrated.cursorBlinking": true
}
```

`editor.cursorBlinking` 只影响代码编辑器，不影响集成终端。合并两处配置后退出 Pi，再运行 `pi -c` 恢复当前会话；聚焦输入框并停止输入，确认光标闪烁。仓库不会自动修改 VS Code 用户配置。

#### tmux 本地多选器

`tmux-pick.ts` 与 tmux Skill 配合：扩展负责本地选择，Skill 负责指导 Agent 操作。依赖本地 tmux；不需要额外 npm 包或 fzf，仅支持 Pi 交互式 TUI。

先在仓库根目录临时试用（不更改全局配置）：

```bash
pi -e ./pi/extensions/tmux-pick.ts --skill ./skills/tmux
```

长期使用时，在确认目标不存在后安装软链接（Skill 已按上文安装则不重复安装）：

```bash
REPO=$(pwd -P)
mkdir -p "$HOME/.pi/agent/extensions"
ln -s "$REPO/pi/extensions/tmux-pick.ts" "$HOME/.pi/agent/extensions/tmux-pick.ts"
```

执行 `/reload` 或重启 Pi。软链接会跟随仓库修改；加载更新仍需 `/reload`。不要同时用 `-e` 和全局链接重复加载。

使用流程：

1. 输入 `/tmux-pick` 并回车。扫描和选择不调用模型，完整列表不进入模型上下文。
2. 用上下键移动、空格勾选多个 pane，回车确认；Esc 取消。列表展示 session/window/pane、程序和本地目录，下方显示当前行的 socket。上下键、确认和取消遵循 Pi 的选择器键位设置。
3. 选中的目标显示在输入框上方的「待发送 tmux」区域，**不占用输入框，不会自动发送**。输入任务，例如「使用 tmux Skill，终端 1 跑测试，终端 2 只查看最近报错」，按摘要中的编号引用目标。
4. 发送下一条普通消息（或 `/skill:tmux` 技能提示词）时，插件才把编号 JSON 定位信息附加到提示词，随后清空待发送选择。完整信息会进入本次对话上下文并消耗输入 token；Agent 仍需检查目标身份、终端状态和操作权限。
5. 再次 `/tmux-pick` 会重新发现目标并恢复仍有效的勾选（也会重新查询之前手动指定的 socket），确认后替换选择；Esc 保留原选择，全部取消勾选并确认则清空。也可用 `/tmux-clear` 直接清空。

`!`、`!!`、其他本地斜杠命令和非交互来源消息不会附加或消耗待发送选择。待发送状态仅保存在内存中，重启、`/reload` 或切换会话后不保留；执行 `/reload` 本身不发送目标，但重新加载会清空状态。附件在输入事件处理时消费，若消息随后被其他扩展拦截或请求失败，不会自动恢复，请重新选择。

自动发现 `/tmp/tmux-<uid>/`、`$TMUX_TMPDIR/tmux-<uid>/` 和继承的 `$TMUX` socket，仅连接当前用户拥有的 socket。不存在的常规目录忽略；失效 socket 或查询失败会提示，其他可用目标仍可选择。不扫描全盘，不读取屏幕历史，也不向 pane 发送输入。

自定义 socket 可临时加入（命令参数整体作为一个绝对路径，含空格也无需引号）：

```text
/tmux-pick /absolute/path/to/socket
```

多个常用自定义 socket 可在启动 Pi 前配置 JSON 数组：

```bash
export PI_TMUX_SOCKETS='["/absolute/path/socket-a", "/absolute/path/socket-b"]'
pi
```

环境变量在 Pi 启动时继承，修改后需重新启动。不同 server 中同名 session 或相同 pane ID 会保留为不同目标；同一 socket 的路径别名和同一 pane 的多个 session 展示会去重。程序名和目录仅是本地线索，不代表 SSH 远端身份。目前不做搜索、持久化选择或任意路径 socket 自动发现。

#### 发送前网络检查

```bash
node install.mjs install network-check
```

安装后 `/reload` 或重启 Pi。也可先用 `pi -e ./pi/extensions/network-check.ts` 临时试用，不要重复加载。

仅处理 TUI 中用户的提交（包括运行中提交的消息），不处理 RPC、非交互调用、扩展注入、工具调用后的续写或本地命令。每次向当前模型的 `baseUrl` 发无认证、无提问内容的 HEAD 请求，不跟随重定向、不调用生成接口。任何 HTTP 响应都放行，包括 401、405、429、5xx；这不是服务健康检查。2 秒超时或请求失败时显示选择器：重新检测、本次跳过检查并发送、取消发送并保留输入；Esc 等同取消。未放行的提问不会进入会话历史。取消时的内联图片暂存在内存，将随下一次交互输入发送；重载或切换会话会清除这些图片。

探测复用 Pi 全局 `fetch` 的代理设置（如全局 `httpProxy`、HTTP(S)_PROXY 和 NO_PROXY），不自行切换代理。提供方专属环境覆盖、认证动态改变的地址、自定义传输或虚拟模型路由可能与探测不同，因此保留单次跳过选项。检查成功也不保证后续模型请求成功；慢网络可能经常触发超时。

人工验证：关闭代理或断开 Wi-Fi 后提交文字，确认失败或超时提示；取消后确认输入仍在且会话没有新增提问；恢复网络后重试。带图片和运行中追加消息的交互也需在实际 TUI 中确认。

#### 桌面完成通知

`desktop-notify.ts` 仅支持本机 macOS/Linux 桌面的 Pi 交互式 TUI，需要支持 `agent_settled` 事件的 Pi。普通终端和 VS Code 集成终端使用相同的系统通知路径；不支持将 SSH / VS Code Remote 上的通知转发到本地。

```bash
node install.mjs install desktop-notify
```

安装后执行 `/reload` 或重启 Pi，再输入 `/notify-test`，无需调用模型即可验证弹窗。也可先用 `pi -e ./pi/extensions/desktop-notify.ts` 临时试用，不要与已安装版本重复加载。

- macOS 使用内置 `osascript`，不指定提示音。若未出现弹窗，检查系统通知权限和专注模式；发送命令成功不代表弹窗可见。
- Linux 使用 `notify-send` 和 `suppress-sound` 提示，需要运行中的桌面通知服务及可访问的用户 D-Bus 会话。Ubuntu/Debian 可安装 `libnotify-bin`，Fedora 可安装 `libnotify`。声音提示是否被遵循由通知服务决定；必要时在桌面设置中关闭通知声音。
- 自动重试、上下文压缩与排队续跑合并计时；超过 10 秒并完全停止后才提醒一次。手动取消、短任务及非 TUI 模式不提醒。
- 通知只含当前目录名与固定提示，不包含回答正文；“已结束”不保证任务成功。弹窗样式、保留记录和锁屏显示由系统控制，目录名仍可能出现在锁屏上。
- 命令缺失或通知服务报错会在 Pi 内显示警告。第一版不做远程转发、点击定位窗口或焦点检测。

运行 `node tests/desktop-notify.mjs` 验证模拟事件与两种系统的命令参数（需要支持 TypeScript 类型擦除的 Node.js）；真实弹窗需在目标桌面通过 `/notify-test` 人工确认。

#### Eva 浅色与深色主题

`pi/themes/eva-light.json` 和 `pi/themes/eva-dark.json` 以 Pi 内置浅色/深色主题为基础，采用 Eva Theme 的蓝色、正文色和 HTML 导出页面背景色，并非完整移植。Logo 和布局不变；open-tui 自动沿用 Pi 的强调色。

先检查目标目录是否有同名文件；如有，比较并备份后再复制：

```bash
mkdir -p "$HOME/.pi/agent/themes"
cp -i pi/themes/eva-light.json pi/themes/eva-mist.json pi/themes/eva-dark.json "$HOME/.pi/agent/themes/"
```

同步主题后再合并 `pi/settings.json` 的 `theme` 设置，默认是 `eva-light`。执行 `/reload`，通过 `/settings` → Theme 选择 `eva-light`、`eva-mist`（柔和墨蓝，灰青绿代码底色）或 `eva-dark`。若希望跟随终端明暗自动切换，将 `theme` 设为 `"eva-light/eva-dark"`。Pi 主题不会更改终端本身的背景色，终端也需选择对应的浅色或深色配色。

### Codex

将 `codex/config.toml.example` 中仍适用的偏好合并到 `~/.codex/config.toml`。保留目标机器自己的 MCP、插件、路径与账号配置；模型是否可用由实际账号/provider 决定。不要直接覆盖整个配置文件。

## tmux 使用

依赖：本地安装 tmux 和 shell；完成标记示例额外使用本地 Python 3 生成随机 token。远程机器不需要安装 Skill 或 Agent。

1. 用户在本地 tmux pane 中建立 SSH、处理主机确认及认证。
2. 告诉 Agent 目标和范围，例如：
   > 使用 tmux Skill，检查默认 socket 的 %0 中已经连接的服务器，只读分析最近的报错；不要改配置或重启服务。
3. Agent 先观察并确认终端状态，再在授权范围内操作。需要密码或人工接管时暂停。
4. 大量输出保存到本地临时文件，按需检索；超时只停止等待，不自动重发或中断。

也可以请求创建独立测试会话。Agent 应立即提供包含真实 socket 路径的监控命令。独立会话不会继承原终端的 SSH 连接。

### 局限与安全边界

- Skill 是操作约定，不是权限隔离、命令白名单或并发锁；Agent 仍具有运行它的用户权限。
- 只读命令也可能泄露敏感信息；捕获前考虑内容，临时文件不要提交到 Git。
- pane 中的 SSH 可能断线回到本地，提示符及 `pane_current_command` 都不是远程身份保证。
- 屏幕捕获不等于原始日志；历史可能截断，全屏界面可能覆盖输出。
- 完成标记只适用于理解其行为的 shell 命令，不是通用 RPC 或可靠的交互程序完成协议。
- 同一 pane 由用户与 Agent 协调轮流输入；不会自动抢占、打断或销毁用户会话。

## 验证

运行 `bash tests/tmux-smoke.sh`。测试使用随机私有 socket 和空 tmux 配置，只清理自己创建的测试 server，不触碰用户现有会话。覆盖字面输入、含退出码的唯一完成标记、大输出落盘，以及停止等待后任务仍能继续完成。

运行 `node tests/tmux-pick.mjs` 检查选择器（需要全局安装 Pi；非标准安装可用 `PI_PACKAGE_ROOT` 指定 Pi 包根目录）。它仅查询私有测试 server，覆盖跨 socket 发现、别名去重、相同 pane ID、错误提示、多选/取消、附件展示与重选、发送时注入与一次性清空、本地命令排除、会话重置、不修改草稿，以及窄屏/中文渲染宽度；不调用模型。

这些测试不覆盖真实 SSH/sudo 认证、人工交接、Agent 自动发现 Skill 或完整 Pi 交互式加载/显示；这些需要在安装后由用户进行交互验证。

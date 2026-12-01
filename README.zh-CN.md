# My Agent Kit

[English](README.md) | 中文

个人 Agent 配置的权威源：通用行为规范、脱敏配置，以及自己维护的 Skills。目前只收录 tmux Skill，不复制整个 Agent 用户目录或上游插件仓库。

## 内容与边界

- `AGENTS.md`：跨项目通用规范，不是仅针对本仓库的开发说明。
- `skills/tmux/`：基于 mitsuhiko/agent-stuff 改写的终端操作 Skill；来源与许可说明见 [UPSTREAM.md](skills/tmux/UPSTREAM.md)。
- `pi/settings.json`：现有 Pi 第三方包声明及个人偏好；第三方插件源码由 Pi 自己安装管理。
- `pi/extensions/`：自有 Pi 扩展，包括本地 tmux 多选器 `tmux-pick.ts`。
- `codex/config.toml.example`：从本机配置人工挑选的偏好，不是完整配置备份。

不保存认证、密钥、会话、缓存、数据库、终端捕获、设备标识和机器专属项目配置。`.gitignore` 只是辅助，提交前仍应检查差异。自有扩展以单文件安装，目前没有 npm 发布或同步框架。

## 安装与同步

以下操作由用户按需执行；仓库本身不会更改全局配置。先进入本仓库根目录：

```bash
REPO=$(pwd -P)
mkdir -p "$HOME/.agents/skills"
ln -s "$REPO/skills/tmux" "$HOME/.agents/skills/tmux"
```

若目标已经存在，先检查并处理冲突；不要用强制覆盖。Pi 支持公共目录 `~/.agents/skills`；在 Codex 中也检查该 Skill 是否被发现及是否被禁用。如果当前 Codex 版本未发现公共目录，可改用 `~/.codex/skills/tmux` 软链接，而不是复制文件；避免重复安装同名 Skill。安装后重启 Agent，确认可找到并加载 tmux Skill。

### 通用规范

要让 Pi 和 Codex 共享根目录 `AGENTS.md`，先比较并备份现有的 `~/.pi/agent/AGENTS.md` 和 `~/.codex/AGENTS.md`，合并仍需要的差异。然后可将这两个文件分别换成指向本仓库 `AGENTS.md` 的软链接。

这会影响所有项目，且以后修改仓库文件会立即影响全局规范；不希望这样时，选择人工同步。第一版没有自动替换任何全局文件。

### Pi

将 `pi/settings.json` 中需要的键合并到 `~/.pi/agent/settings.json`，保留已有的其他设置和包声明。执行 `pi update --extensions` 安装/协调配置中的包，并重启检查加载结果。

不要把全局 settings 文件软链接到本仓库：Pi 会向其写入设备和更新状态。这里保存的是配置输入，不是运行状态。包暂未锁版本；需要复现特定版本时再固定实际验证过的版本。模型名称及 provider 必须在目标机器可用；认证单独配置。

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

#### Eva 浅色与深色主题

`pi/themes/eva-light.json` 和 `pi/themes/eva-dark.json` 以 Pi 内置浅色/深色主题为基础，采用 Eva Theme 的蓝色、正文色和 HTML 导出页面背景色，并非完整移植。Logo 和布局不变；open-tui 自动沿用 Pi 的强调色。

先检查目标目录是否有同名文件；如有，比较并备份后再复制：

```bash
mkdir -p "$HOME/.pi/agent/themes"
cp -i pi/themes/eva-light.json pi/themes/eva-dark.json "$HOME/.pi/agent/themes/"
```

同步主题后再合并 `pi/settings.json` 的 `theme` 设置，默认是 `eva-light`。执行 `/reload`，通过 `/settings` → Theme 在 `eva-light` 和 `eva-dark` 之间切换。若希望跟随终端明暗自动切换，将 `theme` 设为 `"eva-light/eva-dark"`。Pi 主题不会更改终端本身的背景色，终端也需选择对应的浅色或深色配色。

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

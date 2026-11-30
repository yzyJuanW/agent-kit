# My Agent Kit

[English](README.md) | 中文

个人 Agent 配置的权威源：通用行为规范、脱敏配置，以及自己维护的 Skills。目前只收录 tmux Skill，不复制整个 Agent 用户目录或上游插件仓库。

## 内容与边界

- `AGENTS.md`：跨项目通用规范，不是仅针对本仓库的开发说明。
- `skills/tmux/`：基于 mitsuhiko/agent-stuff 改写的终端操作 Skill；来源与许可说明见 [UPSTREAM.md](skills/tmux/UPSTREAM.md)。
- `pi/settings.json`：现有 Pi 第三方包声明及个人偏好；插件源码由 Pi 自己安装管理。
- `codex/config.toml.example`：从本机配置人工挑选的偏好，不是完整配置备份。

不保存认证、密钥、会话、缓存、数据库、终端捕获、设备标识和机器专属项目配置。`.gitignore` 只是辅助，提交前仍应检查差异。将来有自有 Pi 扩展时再添加 `extensions/` 和必要的 package manifest；目前没有 npm 发布或同步框架。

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

此本地冒烟测试不覆盖真实 SSH/sudo 认证、人工交接、Agent 自动发现 Skill 或 Pi 插件加载；这些需要在安装后由用户进行交互验证。

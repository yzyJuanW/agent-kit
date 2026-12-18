# 交互式安装器

[English](installer.md) | 中文 · [返回指南](guide.zh-CN.md)

支持 macOS/Linux、Node.js 20+，无 npm 依赖，只修改当前用户的全局资源。不会安装 Pi、Codex、tmux 或 Node.js 本身。Skills、扩展、主题和 AGENTS.md 默认复制，安装后不依赖仓库位置。选择组件后可选择复制或软链接；命令行用 `--link` 启用软链接，此时须保持仓库位置稳定。复制资源需重新安装以更新；配置合并、Codex 片段及第三方包不受此选项影响。切换方式遇到冲突需在菜单授权或使用 `--replace`，并先备份。

从仓库根目录运行：

```bash
node install.mjs             # 主菜单
node install.mjs install     # 直接进入安装选择
node install.mjs list
```

无参数运行时进入主菜单：安装组件、检查环境、备份与恢复、退出。切换页面会刷新当前界面；安装树按通用 Skills、Pi（扩展、主题、偏好、第三方包、AGENTS.md）和 Codex 分类，默认全部不选。

- `↑/↓` 移动或滚动，`Enter` 进入下一页，`Esc` 返回上一页，`Ctrl+C` 退出菜单。
- 安装树中用空格勾选，`←/→` 折叠或展开。父节点未全选时选中所有后代，已全选时取消所有后代，包括隐藏的节点；`[-]` 表示部分选中。
- 返回时保留安装勾选、折叠状态和光标位置。查看计划后进入确认页，输入 `yes` 再按 Enter 才执行；确认页按 `Esc` 返回计划。
- 执行期间不处理菜单返回键；安装成功后按 Enter 退出，终端保留执行日志。安装失败或恢复执行结束后，按 Enter 返回菜单（返回前请保存日志）。失败时显示错误和已有的恢复提示，不自动回滚。
- 「备份与恢复」查看已有批次及恢复计划，不提供独立全量备份；仍在实际修改前自动备份。

交互菜单需要输入和输出均连接终端；非终端无参数运行显示帮助。显式组件 ID 的命令保持原有行为。菜单始终要求输入 `yes`，即使传入 `--yes`；自动化请明确列出组件 ID。交互安装发现文件冲突时，继续后可选择「备份并替换冲突项，继续安装」；默认返回计划、不覆盖，选择替换后仍须输入 `yes`。授权仅限当前计划，不跳过依赖或路径安全错误；恢复冲突仍需 `--replace`。也可用 `node install.mjs menu --replace` 预先允许替换，或用 `node install.mjs install --dry-run` 只浏览计划。

## Skill 与扩展版本

本地 Skill / Pi 扩展按资源自带的版本比较：升级直接允许覆盖；目标无版本时简单提示后允许覆盖；降级警告并要求在终端输入 `yes`，`--yes`、`--replace` 都不能跳过，非交互降级阻断。同版本内容相同跳过，内容不同或切换复制/软链接仍走现有冲突确认。此规则只免除相应的额外冲突授权，不省略普通最终确认、备份或安全检查；旧位置迁移仍单独确认。恢复不按版本阻止回退。

`list` 显示各组件版本。版本标记随复制/备份/恢复一起保存；软链接会实时跟随仓库，不能固定版本或保护仓库切换导致的降级。版本来源、完整规则、历史依据及 VS Code / 第三方包边界见[版本管理](versions.zh-CN.md)。

## 语言

同一个 `install.mjs` 支持中文和英文菜单、提示、帮助与安装器错误，无需额外入口或依赖：

```bash
node install.mjs install --lang zh
node install.mjs install --lang en
node install.mjs --lang=en doctor
```

`--lang zh|en` 或 `--lang=zh|en` 可放在命令前后。未指定时，按 `LC_ALL` → `LC_MESSAGES` → `LANG` 的顺序使用第一个非空值：中文 locale 使用中文，其他语言或未设置时使用英文。语言选择不修改系统 locale、不写入配置；第三方命令输出和系统原始错误保持原样。命令、组件 ID 和确认词 `yes` 不翻译，同一备份可在任意界面语言下恢复。

## 命令

```bash
# 只读检测；不联网、不执行第三方命令、不创建备份
node install.mjs doctor
node install.mjs doctor tmux pi-ui
node install.mjs install tmux tmux-pick eva-themes --dry-run

# 指定组件安装，仍需交互确认
node install.mjs install tmux tmux-pick eva-themes

# 自动化：明确列出组件并跳过最终确认
node install.mjs install pi-ui pi-memory --yes

# 检查并决定替换冲突后，显式允许替换；仍然先备份
node install.mjs install agents-pi --replace

node install.mjs backups
node install.mjs restore <批次ID> --dry-run
node install.mjs restore <批次ID>
```

命令行的 `--yes` 不允许覆盖冲突，`--replace` 才允许；交互安装也可在冲突选择页明确授权替换。任何阻断项都会阻止整次安装。`doctor` 未指定组件时检查全部；缺少任一组件的依赖会返回非零退出码，不表示已安装的其他组件损坏。`--dry-run` 展示冲突但不执行；阻断错误仍返回非零。无变更时不创建备份。

## 组件与修改范围

| ID | 行为 |
|---|---|
| `tmux` | 复制完整目录（或软链接）到 `~/.agents/skills/tmux`，将 `~/.pi/agent/skills/tmux`、`~/.codex/skills/tmux` 的重复安装列为迁移冲突；授权后先安装统一目录，再备份并移除旧位置。使用仓库版本，不合并旧修改；恢复会还原旧位置 |
| `source-compass` | 复制或链接到 `~/.agents/skills/source-compass`。交互图需另装 `archify` Skill |
| `tmux-pick`、`skill-mentions`、`codex-usage`、`codex-fast`、`thinking-down`、`desktop-notify`、`pi-ade`（仅 Pi 端） | 复制（或软链接）到 `~/.pi/agent/extensions/` |
| `table-borders`（实验） | 复制完整补丁目录（或软链接）到 `~/.pi/agent/extensions/table-borders`，备份并将已安装的 pi-better-render 的 `extensions` 设为 `[]`，由补丁代为加载；保留版本固定和其他字段，不修改上游源码 |
| `eva-themes` | 复制（或软链接）三个主题到 `~/.pi/agent/themes/`，不启用 |
| `eva-light` | 合并 `theme` 设置，要求主题已存在或同时选择 `eva-themes` |
| `pi-ui` | 合并 `hideThinkingBlock`、`showHardwareCursor` |
| `pi-model` | 合并 `defaultProvider`、`defaultModel`，不会验证账号/模型可用性 |
| `agents-pi`、`agents-codex` | 复制（或软链接）到对应用户级 AGENTS.md，影响所有项目；不做语义合并 |
| `codex-snippet` | 复制到 `~/.codex/agent-kit-preferences.toml`，需人工合并，不修改 `config.toml` |
| 第三方包名称，例如 `pi-memory`、`@ff-labs/pi-fff` | 执行 `pi install npm:<包名称>` |

Pi 偏好和第三方包清单唯一来源是 `pi/settings.json`。使用 `list` 查看实际组件；添加本地资源需修改 `install.mjs` 的小型组件清单。当前外部安装项只支持这里声明的 npm Pi 包，不支持任意远程安装脚本或通用插件市场。

第三方命令直接调用、不经过 shell，在 HOME 下运行，输出和输入直接连接终端。不会自动提权、重试、安装缺失依赖或更新其他包。现有同名 npm 包声明（包括固定版本、资源过滤）会保留并跳过；这表示“已声明”，不是安装缓存或运行时加载验证。新安装检查退出码和包声明，加载效果仍需重启 Pi 验证。现有声明缺少缓存时，应由用户使用 Pi 自己的包管理命令处理。

`table-borders` 要求 `pi-better-render` 已声明且默认 npm 缓存中有渲染器入口和表格源码；缺少时阻断整次安装，不隐式联网。先单独执行 `node install.mjs install pi-better-render`；已有声明但缓存缺失时用 Pi 包管理修复，再安装补丁。补丁会明确覆盖原包的 `extensions` 过滤为 `[]`，避免重复加载；版本固定和其他资源过滤保持不变。恢复对应批次会同时还原补丁目录和原配置。仅支持已验证的 npm Pi CLI 加载方式，运行时兼容范围见[补丁说明](../pi/extensions/table-borders/README.md)。

配置键按所选项合并，除上述补丁入口切换外，其他键和包声明保留；JSON 会重新格式化。不输出旧配置值，以免暴露秘密。非法 JSON、settings 软链接、目标目录冲突或 HOME 下的软链接父目录均阻断，不会穿透链接改写其他路径。设置了 `PI_CODING_AGENT_DIR` 时拒绝 Pi 组件安装；第一版只支持默认用户目录。检测不是第三方代码的安全审计，也不扫描所有自定义资源路径。

## 备份与恢复

每次实际修改前自动创建：

```text
~/.local/state/agent-kit/backups/<批次ID>/manifest.json
```

清单同时保存操作记录和恢复数据：普通文件的原始字节（base64）与 POSIX 权限、软链接指向、原先不存在的状态。Skill 和 table-borders 目录递归记录内容和目录权限，作为整体备份、替换和恢复；恢复时会检查整个目录的后续修改。只读取本次管理的文件，不复制整个用户目录。目录权限为 `0700`，清单为 `0600`；**base64 不是加密**，配置可能含密钥，不要提交或分享备份。

每一步先保存原始状态，再修改，最后记录结果；备份失败不执行该步。安装失败停止后续步骤并显示恢复命令，不自动回滚。空目录不会清理；不保留 ACL、扩展属性、时间戳或硬链接关系，不提供断电级事务保证。

恢复采用整文件恢复，不做反向合并：

- 文件仍与安装后的记录一致：正常恢复。
- 原本不存在：删除此次创建的文件、Skill 目录或链接。
- 已经恢复：跳过。
- 安装后被修改，或进程中断导致缺少完成记录：默认阻断。人工检查后可用 `restore <批次ID> --replace`。
- 恢复本身也会先创建新备份，因此强制恢复前的当前内容仍可找回。

第三方命令仅备份已知的 Pi settings 文件。包缓存、依赖、安装脚本产生的文件等不会自动卸载或撤销；恢复配置不等于撤销整个第三方安装。第三方代码可拥有当前用户权限，也可能破坏备份本身，备份不是安全沙箱。没有自动删除旧备份的策略；确认不再需要后可人工删除相应批次目录。

安装和恢复使用独占锁避免多个安装器同时运行，但无法阻止 Pi 或编辑器修改配置。执行期间请关闭会写配置的程序。异常终止可能留下 `backups/.lock`；仅在确认没有安装器运行后手动删除它，再检查备份并恢复。

## 验证

```bash
node --check install.mjs
node --check installer-ui.mjs
node tests/install.mjs
python3 tests/install-ui-pty.py
```

测试使用临时 HOME 和假的 Pi/tmux 命令，不触碰真实全局配置、不访问网络。覆盖只读预览、幂等、冲突、合并保留、权限、链接恢复、恢复后续修改保护、外部命令失败和中断记录，以及 table-borders 的依赖检查、整目录复制／软链接、原包入口切换与批次恢复。另覆盖语言参数、locale 优先级、中英文输出及跨语言恢复，以及目录/单文件/拆分组件的版本升级、无版本接管、数字版本比较、非交互降级阻断、非法版本、同版本冲突和版本恢复。伪终端测试需要 Python 3，覆盖菜单返回、保留选择、折叠节点全选、确认取消以及实际安装、恢复和 CLI/菜单降级输入 `yes` 的确认与取消（隔离 HOME，不联网）。真实第三方安装和不同终端的目视效果仍需人工验证。

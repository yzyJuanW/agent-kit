# Pi ADE

让 VS Code 的 **Agents** 侧栏列出本窗口集成终端中的本机 Pi TUI。点击状态栏的 **Pi** 打开侧栏。对话、确认和停止仍在原生终端中完成。

## 安装与撤销

需要本机 macOS/Linux、VS Code ≥ 1.100、可从 VS Code 环境 PATH 运行的 `pi`、支持 `agent_settled` 和 `ui_prompt_start/end` 的 Pi。打包使用 Node.js 22+。从 agent-kit 根目录运行：

```sh
node install.mjs install pi-ade
(cd vscode/pi-ade && npx --yes @vscode/vsce@4.1.1 package --no-dependencies --allow-missing-repository --skip-license -o /tmp/pi-ade.vsix)
code --install-extension /tmp/pi-ade.vsix
```

已有 VSIX 可跳过打包。先安装两端，再在已有 Pi 中执行 `/reload`；如 VS Code 提示，按提示重载窗口。扩展也会检查已打开的终端，无需重建 shell。Pi 端支持安装器的 `--link`、冲突备份与恢复；安装前可加 `--dry-run` 预览。安装器仅安装 Pi 端。

撤销：`code --uninstall-extension agent-kit.pi-ade`，再用 `node install.mjs backups` 找到本次独立安装批次，先运行 `node install.mjs restore <批次ID> --dry-run`，核对后去掉 `--dry-run` 恢复整个批次。再次重载 Pi。VS Code 端如需回退，重新安装原 VSIX。

## 使用

- 直接在集成终端运行 `pi`，或点 Agents 的 **+** 选择工作区项目或其他目录。后者直接启动 Pi，不经过 shell 别名。默认名是目录名和会话 ID 末六位；悬停查看完整目录、会话 ID 和进程 PID。铅笔按钮只修改显示名，不修改 Pi 会话。
- 侧栏用铃铛、信封、脉冲和空心圆区分等待交互、本轮结束未读、工作中和空闲。状态旁显示持续时间，例如 `1h5m`。角标只统计等待和未读，合计为零时隐藏。
- 状态栏显示会话总数，只有等待或未读时才追加对应图标和数量。悬停查看四种状态的数量。
- 工作中表示 Agent 正在运行，包含自动重试和排队续跑。等待交互表示 Pi 扩展打开了阻塞式交互，查看不会解除。状态不涵盖任意终端输入、外部程序、所有内置选择器或独立的 `/compact` 命令。
- 本轮结束只表示收到 `agent_settled`，取消或失败也可能结束。即使终端已选中也先保留未读；点击条目或切换到此终端才清除。VS Code 不提供精确的面板可见性。不会自动切换终端或发送系统通知，其他通知插件独立工作。
- Pi 断开立即隐藏条目，同一终端的同一进程、同一会话重连可沿用改名和已读标记。更换会话、关闭终端或重启 Extension Host 会重置窗口内元数据；不保存历史。

## 边界与排障

仅支持本机、每个终端一个前台 Pi。依赖 `TERM_PROGRAM=vscode`、VS Code 提供的终端 PID 和 `/bin/ps` 的父子关系；不支持 Remote SSH、Dev Containers、WSL、外部终端、脱离进程树的 tmux 会话或其他 CLI。终端进程未就绪时可能需要等待几秒。

Pi 仅发送 PID、会话 ID、工作目录、状态、状态开始时间，不读聊天、工具参数、提示标题、按键或 Pi 会话名。两端仅查询进程号和父进程号。通信走 `/tmp/pi-ade-<uid>/<终端PID>.sock`，目录必须由当前用户拥有且权限为 0700。以本机用户为信任边界，不防同用户恶意进程。连接失败不阻塞 Pi；检查 VS Code 的“输出 → Pi ADE”、Pi 错误输出及目录权限。

## 开发验证

在仓库根目录运行：

- `node --test tests/pi-ade.mjs`：检查会话状态和真实本机 IPC，需要支持 TypeScript 类型擦除的 Node.js。
- `bash tests/pi-ade-typecheck.sh`：在临时目录通过 npm 安装固定版本的 TypeScript 和 Node、VS Code 类型，检查 Pi 端 TS 与 VS Code 端 JS，完成后清理。默认使用 npm 全局 Pi；其他安装方式可将 `PI_PACKAGE_ROOT` 指向 Pi 包根目录。
- `bash tests/pi-ade-smoke.sh`：需要桌面环境和 `code` 命令；可用 `VSCODE_EXECUTABLE` 指定启动程序。打开独立测试窗口，加载仓库中的 VS Code 扩展，检查行内容、悬浮提示与计数，并验证视图聚焦、终端端点注册和关闭清理。不运行 Pi、不安装到个人配置，也不测试界面布局。

## 手动验收

1. 用两个本地 VS Code 窗口打开不同项目；分别手动执行 `pi` 和用 **+** 启动。确认列表不串窗，新建 Pi 终端有机器人图标，手动终端图标不变。检查状态栏计数和悬浮目录。
2. 点铅笔改名，点击条目定位。执行 `/reload`，再执行 `/new`，确认前者保留改名、后者恢复默认名。
3. 发起一轮任务，触发扩展确认并切换终端；确认等待只随真实交互结束。等待本轮结束，验证未读和点击/切换已读。
4. 退出 Pi、关闭终端或终止测试进程，检查条目消失。重载测试窗口，确认仍存活的终端可以重新关联。

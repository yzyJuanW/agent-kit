# 表格行分隔补丁（本机实验）

为 pi-better-render 的每条正文记录之间增加横线，保留原有竖线、外框、主题、列宽计算、中文处理与单元格内换行。横线只画在整条记录结束之后，不分隔同一记录的折行。不改变原始消息、模型上下文或会话文件。

## 原理与边界

这是独立扩展，不修改 Pi 或 pi-better-render 的安装文件。它读取已安装的 pi-better-render，使用 npm Pi CLI 自带的 jiti 编译器加载，在内存中仅替换 `src/core/render/table.ts` 的正文行循环。随后完整委托原插件注册生命周期与命令，因此 `/better-render`、数学公式、代码复制等功能仍由原插件实现。

- 已在 pi-better-render **0.6.0** 与本机 npm Pi CLI 上验证；不承诺支持打包二进制版 Pi。
- 不复制一套表格渲染器，也不扫描屏幕上的线条猜测记录边界。
- 加载时禁用编译器的磁盘缓存，不改写上游源码或其编译缓存。Pi 自身的常规扩展加载不受影响。
- 补丁要求原始循环精确且唯一匹配；上游改动后不猜测适配，而是报错。报错后应停用补丁并恢复原插件入口。
- 只补齐正文横线，不调整列宽策略。非常窄时仍沿用上游已有的卡片回退，不额外引入布局切换。
- 不增加模型指令、工具或命令，不处理用户消息或思考块。

## 安装与试用

1. 先确保 `pi-better-render` 已声明且安装到默认 Agent 的 npm 缓存。尚未安装时，运行 `node install.mjs install pi-better-render`；已有声明但缓存缺失时，使用 Pi 自己的包管理命令修复。补丁安装不会隐式联网安装依赖。
2. 在仓库根目录运行：

   ```sh
   node install.mjs install table-borders --dry-run
   node install.mjs install table-borders
   ```

   也可在 `node install.mjs` 菜单的 Pi → 扩展中选择 `table-borders`。默认复制整个补丁目录，使用 `--link` 则软链接整个目录；已有内容不同时需授权替换。
3. 安装器自动备份并将原包条目改为对象形式，设置 `extensions: []`，关闭直接扩展入口；原版本固定与其他资源过滤保持不变。包仍由 Pi 管理，配置变更与补丁目录一起纳入恢复批次。
4. 在 Pi 执行 `/reload`。若之前关闭了富文本渲染，再执行 `/better-render on`。
5. 用包含多条长记录的 Markdown 表格，收窄、拉宽窗口检查。不要使用代码块模拟表格。

**不能同时启用原包的直接入口和这个补丁**，否则原插件会重复注册。补丁默认从当前 Agent 目录的 `npm/node_modules/pi-better-render` 加载；测试或自定义位置可设置 `PI_BETTER_RENDER_ROOT`。

## 撤销

通过安装器安装后，使用输出的 `node install.mjs restore <批次ID>` 恢复安装前的补丁目录和配置，再 `/reload`。安装器采用整文件恢复，若之后修改过 settings 或补丁目录，会默认阻断；请先检查差异，不要盲目强制覆盖。

若之前是手动试用，则将本补丁目录移出 `~/.pi/agent/extensions/`，并将原包条目恢复为试用前的值（简单情形是 `"npm:pi-better-render"`），然后 `/reload`。若安装器接管前已经手动启用补丁，恢复批次只会回到那个已启用状态，不等于卸载。若重载异常，退出并重新启动 Pi。

## 验证

```sh
node tests/table-borders.mjs
python3 tests/table-borders-pty.py
```

需要本机 npm Pi、已安装的 pi-better-render；PTY 测试还需要 Python 3 和 tmux，使用私有 tmux server、隔离 Agent 目录与伪造的历史会话，不请求外部模型。可用 `PI_PACKAGE_ROOT` 和 `PI_BETTER_RENDER_ROOT` 指定安装位置。

检查包括正文记录分隔、中文长文本、120/80/46/30/22 列、全部流式前缀、ANSI 颜色、嵌套表格、代码块隔离、代码复制按钮坐标、上游窄屏回退、生命周期一致性及上游源文件不变。实际 CLI 测试覆盖全屏／普通模式、宽度切换、重载与中文加粗补丁共存。

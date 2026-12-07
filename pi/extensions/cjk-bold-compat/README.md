# 中文加粗显示兼容补丁

这是独立的 Pi 全局扩展，不修改 pi-better-render、pi-open-tui 或 Pi 的安装文件。
通过公开的 registerMarkdownTransformer 接口，只规范化助手正文的显示副本。
原始消息、模型上下文和会话文件不变。当前 pi-better-render 的 RichMarkdown 会调用此接口。

## 使用与移除

1. 在仓库根目录运行 `node install.mjs install cjk-bold-compat`，再在 Pi 输入 `/reload` 加载扩展。
2. 输入 `/better-render on`，用新回复检查 `**标题：**正文` 的显示。
3. 撤销：将整个 `cjk-bold-compat` 目录移出 `~/.pi/agent/extensions/`，然后 `/reload`。

插件升级不会覆盖此目录。若上游修好了中文强调规则，移除本扩展即可。
如果未来 pi-better-render 不再调用 Markdown transformer，本扩展将无法对其生效。

## 范围与限制

- 仅处理标签包含汉字、中文冒号在加粗范围内、结束星号后紧接汉字的写法：
  `**标题：**正文` → `**标题**：正文`。冒号因此不再加粗。
- 支持能够按原文对齐 token 的段落、标题、列表、引用；不猜测无法对齐的嵌套结构。
- 不处理表格单元格，也不承诺完整的中文强调语法兼容。
- 跳过代码、链接、图片、HTML 和转义内容。
- 为保护 pi-better-render 独有的数学公式语法，含 `$`、`\(`、`\[` 的整个 token 容器不处理；
  例如同一段落含公式时，其普通文字也暂不修复。
- 不修改用户消息或思考块。不增加命令、配置项、网络请求或依赖。

## 验证

在仓库根目录运行 `node tests/cjk-bold-compat.mjs`，需要全局安装 Pi，或设置 `PI_PACKAGE_ROOT`。

测试包含已知问题、受保护内容、流式前缀、幂等性及仅助手正文的注册范围。
另可设置 `PI_BETTER_RENDER_ROOT` 为已安装 pi-better-render 的根目录，直接调用其
lex() 验证流式和最终状态都能产生 strong token；未设置时不运行此集成检查。

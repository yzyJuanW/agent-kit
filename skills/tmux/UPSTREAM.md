# 来源与修改

本 Skill 参考并改写自 [mitsuhiko/agent-stuff 的 tmux Skill](https://github.com/mitsuhiko/agent-stuff/tree/0865c849befd2021490679f96a8dee58c84ac857/skills/tmux)。

- 上游提交：`0865c849befd2021490679f96a8dee58c84ac857`。
- 上游仓库根许可为 Apache-2.0，原文保存在本目录 `LICENSE`。
- 上游 `SKILL.md` 的 `license` 字段却标为 `Vibecoded`，与根许可标注不一致；这里保留这一事实，不将该字段解释为另一份明确的标准许可，也未替上游解决此歧义。若需对外分发，应先向上游确认 Skill 的适用许可。
- 本版修改：已有用户 pane 优先；去除 Claude 专属路径和默认调试器；统一 socket 路径语法；补充授权、认证交接、并发输入、超时和捕获限制；提供可选的 shell 完成标记示例。
- 未复制上游的 `find-sessions.sh` 和 `wait-for-text.sh`。发现和捕获直接使用 tmux，避免引入已发现的格式和 socket 处理问题。

本地修改不自动跟随上游更新。更新时只比较 tmux 目录并人工挑选需要的变化，不覆盖本地安全边界。

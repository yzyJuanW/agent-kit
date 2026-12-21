# 按需生成或更新局部交互图

只在当前阅读任务中明确请求交互图或 HTML 时执行。按 `tasks.md` 确认原任务，按 `views.md` 核实关系。更新时先辨明原图和这次要改的范围；候选不唯一就问。普通轮次、恢复或源码变化不触发重建。

先从原仓 `resume` 确认模式和实际读源。任务和图始终存原仓，取证只从任务的实际读源：工作区为原仓磁盘，固定/个人模式为指定副本和source_head。固定副本漂移、释放或不可用时停止新取证，不回退主仓HEAD、索引或磁盘；仅查看旧图或显式历史复验按第4节处理。

**所有出口原地停留。** 保留路线、视角、节点内下一待讲处、临时和默认深度、已讲/跳过、支线与返回栈。查图时看到的代码不算已讲。除明确开启保存或更新许可记录外，不改阅读进度和指纹。结束照常报当前位置、下一待讲和支线返回点；另有明确推进指令才推进。页面只供查看、定位和导航。

## 1. 确认工具、范围和许可

- 读取已安装 Archify 的 `SKILL.md`，仅走 native diagram。确认有 shell、Python 3.9+、Git、Node.js 18+、Archify CLI、Chrome/Chromium 或 Edge。浏览器检查会用临时目录。工具不可用或不允许临时写入时，说明限制，以文字或简图回答原问题；不安装、不手写替代页面。
- 按 Archify 的 `references/repository-authoring.md` 核实实际读源所属仓库身份（状态用 `git --no-optional-locks status --short`，不输出凭据）。围绕问题读取当前正文，记录范围、条件、未展开项及路径、符号、闭区间行号。单父层级用 tree，模块用 architecture，条件分支用 workflow，调用/异步交接与返回用 sequence，共享状态可用 dataflow。分别核实提交、同步返回、消费、回调和完成；无依据的先后或运行时目标保留未知。
- 画图请求不等于写许可。按 `tasks.md` 核实已保存任务及许可，缺少时先问，获准后沿用原位置补存。说明图在本任务目录按版保留，HTML 和清单会显示去凭据的 origin 身份、路径、行号或修订信息；`local-only` 保留检索定位，不提供仓库或源码超链接。若不允许披露，不生成。
- 列出最少的依据文件白名单，逐个审查**整份文件**是否允许留存，核实跟踪状态。只选仓库内普通文本源码。敏感内容、忽略项、合并冲突、链接、子仓库和不支持的路径停下说明；脚本的常见敏感文件名拦截不能代替内容审查。未跟踪文件须用户逐个明确同意。
- 与固定 HEAD 内容有差异时，必须有**本阅读任务单独的明确授权**。可问：“允许本任务按图保留这些源码全文副本，并在每版独立的本地 Git 仓创建不推送的快照提交吗？图中会显示仓库身份和位置，不提供源码链接。未跟踪的 … 是否也允许复制？”说明任一文件不同就需复制本图全部依据，含未改文件。将许可来源、范围、获准的未跟踪路径按 `tasks.md` 用 `save` 记入原任务进度的 Permission，保持位置不变；保存许可、其他任务或功能开发批准均不算。未获许可时给原地简图，不静默切到已提交版本。

## 2. 准备独立版本

在目标仓库内运行，替换尖括号占位符，路径分别引用。`<skill>` 是本技能绝对目录。首次和每次更新都运行 prepare，不复用旧版产物：

```sh
python3 -B <skill>/scripts/diagrams.py prepare <task> <type-slug> <path> [<path> ...]
```

- 使用原任务名、英文短名（如 `sequence-submit`）和仓库相对文件名。仅在许可成立时追加 `--allow-snapshot`；每个获准的未跟踪文件既列入路径又追加一次 `--allow-untracked <path>`。提示缺少许可时先问，禁止自行重试授权。
- 读取返回的 `directory` 和其中的 `manifest.json`。同秒冲突自动加后缀。全部文件实际磁盘字节与本任务读取提交相同时 `repo_root` 为实际读源根，直接引用固定提交（固定/个人模式不跟随原仓HEAD）；否则为本版 `evidence/`，采用磁盘最终字节，不拼接暂存和未暂存差异。对照清单中的任务 `task_id`、实际读源 `source_root`、读取提交 `head`、证据 `revision`、各路径 HEAD/index/磁盘 blob 和 SHA-256，核对选中的证据正文与图意。隔离版须在图中明确“本地工作区局部快照，未推送”，不要称为原仓 HEAD 或远端版本。
- 图形产物只写本次 `directory`，保留候选、清单、回执和独立证据仓以供复验。不要写项目 `.archify/`、索引、共享配置或其他任务。失败时报告已留存内容，不删除旧版。

## 3. 生成和核验

1. 按 Archify Type router 读取 authoring-defaults、对应示例和所需 schema。以当前问题、范围、遗漏和已核实的调用/交接证据编写 `candidate.json`。用清单的 `url`、`revision` 与 `link_mode: "local-only"` 填写 `meta.repository`，`meta.output` 为当前目录下的 `<slug>.html`。每个主要元素标 `sources`，每项最多三个区间；边和消息依据放在发起调用、写入或转换的主体上。不能用目录证明行为。没有可信 origin 或提交时不伪造。
2. 在 `directory` 内执行（`<archify>` 是已安装 Archify 绝对目录，`<repo_root>` 严格取自清单）。仅本次进程关闭更新检查：

   ```sh
   ARCHIFY_UPDATE_CHECK_DISABLED=1 node <archify>/bin/archify.mjs finalize <type> candidate.json <slug>.html --repo-root <repo_root> --quality showcase --json
   ```

3. 退出 0，摘要 `ok=true`，validate、deliver、check、browser-check 均 pass，`browserCheck.ran=true`；`repositoryReferences.status=verified`，revision 与清单一致，count 等于实际引用数且非零。对照最终候选逐项复核路径均在清单内、行号、关系及省略范围。按 Archify 要求处理布局建议；失败按 delivery-contract 限次修复。仅同一请求修复复用本版；到过 browser-check 后重跑用新的 `--out-dir review-<n>`，它不保护 HTML 和 delivery 回执。改变证据集须重新核准、另建版本。
4. 交付前回**原仓根**运行 `python3 -B <skill>/scripts/diagrams.py verify <task> <version>`（version 是 directory 最后一段）。成功后给 HTML 链接、范围和关键结论，标明版本来源和脏路径。自动浏览器检查不等于目视；需要目视时按 Archify visual-check 在本版独立目录留证，实际看过截图才报告目视结果。
5. 任一步失败、来源漂移或缺少验证能力时，说明失败环节和未验证部分，保留旧图，回到文字简图。即使已有 HTML 也不把本次失败当作新交付成功，不绕过检查或自行改用其他版本。

## 4. 历史查看与证据复验

- 区分三个独立结论：旧HTML能打开；历史固定来源可复验；当前实际读源与本图一致。历史可看不证明另两项。保留HTML、候选、manifest和原finalize/浏览器回执，不覆盖或改写旧回执冒充重新通过。
- 默认 `verify <task> <version>` 仍是交付前的当前一致性核查：验证实际读源、固定提交/磁盘/索引及局部证据。不因原仓前进判定固定副本失效，也不把索引中间版本当磁盘依据。来源漂移、释放、缺失或未完成生命周期阶段时不能继续新画图。
- 显式 `verify <task> <version> --historical` 仅验证固定证据，返回historical_verified及current_source=not-checked，不修改历史文件。通过任务稳定身份及当前绑定仓库的去凭据身份核验；直接引用在绑定仓库对象库按原revision读取，局部证据只认当前图版相对位置evidence/的独立仓库。固定对象内容和记录范围必须匹配保存指纹，缺对象、证据仓缺失或不匹配均失败，不跟随manifest旧绝对路径找另一个仓替代。
- 在异路径副本上，只有先按任务绑定规则明确核实身份后才能历史复验；本命令不是迁移、重绑或本机释放授权工具。原HTML可能继续打开，但来源无法复验时必须标明。历史复验不重新运行finalize，不声称浏览器重新检查或当前源码一致。
- 08生命周期只允许本工具声明的任务内 `diagrams/<版>/evidence` 独立证据仓作为记录资产：manifest与任务身份和局部证据一致、普通本地.git目录、无符号链接或外接工作树。完整枚举含.git的记录指纹，释放保留旧图和证据；未知嵌套仓、缺失凭据/证据或变化仍停止，不以旧绝对路径授权。删除仍需完整范围预览和确认。

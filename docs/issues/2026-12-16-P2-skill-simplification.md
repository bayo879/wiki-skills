# 按「约束在不配合时是否生效」删减 skill 载体

优先级：P2（结构性简化，不阻塞现有功能）

## 判据

skill 是给 agent 读的提示词 + 可调用脚本，不是能强制执行的环境。因此每条设计只问一件事：

> **这条约束，在 agent 不配合时还能生效吗？**

- 能生效 → 程序强制（原子写、路径边界、逐字比对）→ 保留。
- 只在配合时生效 → 文字指导 → 要么删，要么明确写成建议，不再包装成强制。

当前有相当一部分属于后者，却按前者实现：用代码强制了一个 agent 本来就做得到的判断，或写了几十行规则去规定模型本来就会做的事。

## 动线实测补充（2026-12-16）

按四个核心场景逐条对着命令返回验证，补充以下发现。前三条是缺陷，优先级高于本文其他清理项。

### A. `snippet` 用 `terms[0]` 定位，多关键词时展示不到命中内容

`search.py` 的 `snippet(body, terms[0] if terms else '')` 只按第一个关键词定位窗口。

实测：页面标题含「批准」、正文 200 字后含「金额」，执行 `query 批准 金额` 返回的
snippet 是 180 字无关填充，`'金额' in snippet` 为 False。agent 据此会误判该页不相关，
或被迫再 `query --page` 读全文。

**这不是冗余，是误导。** 改为在所有关键词中取正文里最早出现的匹配位置，或取匹配最长的
那段上下文。

### B. `query` 静默全库跑 `check_files`，结果丢弃

`search.query_files` 调用 `check_files` 仅用于判断页面 status，但元数据、links、逐字引用
的校验结果并未进入返回。实测 200 页库：query 61ms 中 40ms（66%）耗在这里。

**每问一句话都把全库证据链重校验一遍然后丢掉。** query 只需 raw 完整性轻校验，不需要
结构/引用检查。

### C. `check` 与 `status.checks` 输出逐字节相同

实测 diff 确认 `status.data.checks` 与 `check.data` 完全一致（同为 `{errors, warnings, counts}`），
且 status 内部已调用 `check_files`。curation 第 6 步要求跑 status，operations 又把 check 列为
常用命令，agent 极易两者都跑、做重复工作。

`check` 的独立价值只剩「要退出码拦截」，文档应把它降级为可选，而非动线中的固定动作。

### D. `load` 重复 list 的 17 个键

`workflow load` 的 `data.workflow` 与 list 项键完全相同（id/source/name/description/tags/
path/valid/…共 17 个），agent 典型动线是 list 挑 id 再 load，元数据重复一遍无意义。
真正需要的只有 `content`、四个分类步骤数组和 `resources`。

### E. `workflow search` 在多数库中多余

`list` 已返回全部工作流含 `description`/`tags`，agent 自己能筛。通常一个库只有几个工作流，
list 一次即够。保留命令，但不应作为动线固定步骤。

### F. 建库动线中 `context` 的可替代性（复核上文待删项 3）

实测确认 context 的四个部分全部可推导：`status` 与 status 命令输出重复；`pages` 目录直接读
`wiki/pages/*.md` frontmatter 得到完全相同结果；`referenced_pages` 由页面自身 `sources:`
反查即得；`diagnostics` 已含在 `status.checks.errors`。结论与上文待删项 3 一致。

## 待删减项

### 1. `workflow_steps.py` 的步骤类型强校验

- **现状**：`_contract()` 要求 `## 步骤` 每项以 `tool:/human:/agent:/verify:` 开头、标记后有内容、至少一项 `tool`。不满足则 `valid=false`，`search` 搜不到、`load` 拒绝加载。
- **判定**：agent 不 load 工作流，这些校验一行都不跑；agent load 了，也完全可以无视步骤类型自己干。**只在 agent 恰好配合时生效**，而配合的 agent 本就不会乱来。
- **实际代价**：用户手写流程少标一个 `verify:`，整个工作流不可检索、不可加载。这不是防错，是把编辑成本转给用户。
- **改法**：保留 `parse_steps` 做结构化展示（load 时分类列出步骤，对 agent 有用），删除 `_contract` 的拦截与 `E_WORKFLOW_INVALID` 路径。`valid` 字段退化为「可读」，不再表达「合规」。
- **波及**：`workflows.py`（`_entry`、`load`、`match`）、`skills/zj-llm-wiki/workflows/workflow-review/WORKFLOW.md`、`docs/readme/workflows.md`、`tests/test_file_search.py` 中 `test_invalid_steps_are_discoverable_for_repair_but_not_usable`。

### 2. `topics.py` 的引用解析器

- **现状**：`parse_refs` + 四种前缀（页面/原文/话题/工作流）+ NFC 归一化 + 约 80 行扫描，产出 `refs` 字段塞进 query 结果。
- **判定**：话题明确「不是正式知识页，不走证据检查」。既然不校验，解析结果只用于让结果里多一个字段。**213 行的维护成本换一个不参与任何判定的展示字段**。
- **附带问题**：`missing` 字段实测不生效（`docs/issues` 中已有记录），即这个解析器连自己的展示价值都没兑现。
- **改法**：话题保持纯 Markdown。`query` 命中给 `path` 与 `snippet`，agent 自己打开文件读依据。删除 `parse_refs`、`REF_KINDS`、`_append_ref`、`_blank_refs`。
- **波及**：`topics.py`、`skills/zj-llm-wiki/references/workflows.md`（话题一节）、`docs/readme/topics.md`、`skills/zj-llm-wiki/workflows/topic-exploration/WORKFLOW.md`（第 9 步的 `refs`/`missing` 复核）。

### 3. `context` 命令的预组装

- **现状**：`build_context` 把 status、sources、pages 目录、`referenced_pages` 拼成一个大对象，目的是减少 agent 的工具调用次数。
- **判定**：agent 直接 `status` + 读 `wiki/pages/` 即可完成同样的事。预组装省下的调用次数，换来的是一份必须维护的输出契约（`docs/readme/cli.md` 中 context 段落是最长的一节）。
- **隐性误导**：`referenced_pages` 读起来像影响范围，文档却要反复澄清「不是影响范围上限」。**需要一个字段配一段免责声明，通常是这个字段本身有问题**。
- **改法**：删除 `context` 命令，把 `referenced_pages` 的语义并入 `status`（或干脆不做——页面已声明 sources，agent 反查得到）。`operations.md` 的建库流程改为 `ingest` → `status` → 自行读 pages 目录。
- **波及**：`context.py`、`cli/__init__.py`、`docs/readme/cli.md`、`skills/zj-llm-wiki/references/operations.md`、`curation.md` 第 1 步、`tests/test_file_context.py`、`tests/test_file_cli.py`。

### 4. `curation.md` 的选题判断段

- **现状**：第 17–26 行整段规定如何分页：「页面是主题聚合器」「`部门会议` 可建，`2026-11-27 部门会议` 并入」「单次会议/单份通知默认不单独建页」「不要按文档章节机械拆页」。
- **判定**：分页是模型本来就会的判断，写得再细也覆盖不了边界案例（「季度经营分析会纪要」该建还是该并？）。**约束密度高、可执行性低**。
- **反向风险**：规则越具体，agent 越照字面套。「通知要并入主题页」可能让它把一份真正独立的通知硬塞进不相关页面。**这类规则实际效果可能为负。**
- **改法**：保留「一个来源可支持多个主题、一个主题可汇聚多个来源」这类结构性事实，删除具体命名与分页判例。把「会被单独检索吗」一条上提为唯一判据。
- **波及**：`skills/zj-llm-wiki/references/curation.md`。

## 明确不删的

| 模块 | 保留理由 |
| --- | --- |
| `manifest.py` 指纹与稳定 raw 路径 | LLM 算 blake2b、维护稳定映射不可靠 |
| `workspace.py` 路径边界与原子写 | 安全边界，agent 无法保证 |
| `validation.py` 逐字引文比对 | 「可追溯」的唯一硬保证 |
| `ingest.py` / `documents.py` | LLM 读不了 Office/PDF 二进制 |
| `coverage.py` 即时计算 | 防完成标记漂移，已验证有价值 |

## 执行顺序

- **动线实测 A/B/C（snippet 定位、query 全库校验、check 重复）是缺陷，可先修，不受四组串行排期阻塞。**
- 结构性简化（本文待删减项 1–4）必须在 A/B/C/D 四组修复收尾之后执行。理由：本轮简化会改动
  `workflows.py`、`topics.py`、`context.py` 的输出契约，与四组并行会撞车，且会让已写的契约测试
  大面积返工。

建议四组完成后整体执行，一次提交，避免中间状态。

## 验收

- 删除后 `selftest` 全绿；删除项的测试同步删除，不保留死测试。
- 文档中不再出现「必须/不得」用于描述模型判断类行为的表述。
- 记录每个删除项的行数变化，给出总量对比（当前：脚本 2305 行、文档 363 行）。

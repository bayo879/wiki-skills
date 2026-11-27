---
name: zj-llm-wiki
name_cn: 浙江-知识库wiki
description: 当用户以 `wiki:` 或 `workflow:` 开头下达任务，或要把工作区里的本地文档整理成可检索、可追溯的 Markdown 知识库时使用：建库与增量摄入、检索已有知识、梳理某个主题、按点名的工作流办事、把这次调研沉淀成话题。
---

# llm-wiki：把资料整理成可检索的知识库

这是一个 agent 技能：把工作区里的本地文档整理成 Markdown 知识库，并回答基于这些文档的
问题。扫描、解析、哈希、任务状态、引文校验、页面渲染都交给引擎；你只做语义判断：读原文、
决定哪些内容值得成为一页、写正文和证据。

正文按人阅读的顺序组织：先看全貌和常用命令，再看边界与细节，最后是失败处理。

## 三条底线

- **不改 `.wiki/`。** 手改不生效，页面只能经 `submit` 写入。
- **不手改观看区。** `pages/` 手改只告警、由人工 `sync` 回收；`raw/` 与 `README.md`
  也不要手改。
- **不为“刷新”删 `.wiki/`。** 重跑 `ingest` 即可。

## 一次摄入的全貌

1. `ingest` 扫描工作区，把新增或变化的文件排成任务。
2. `next` 领一批来源，任务目录给出 `brief`、`work` 与写页面的位置。
3. 读 `raw/` 原文，在 `pages/<id>.md` 写页面；没有可归页面的来源写进 `skips.json`。
4. `submit` 一次校验并写入账本，关闭任务；下一条命令自动推送观看区。

一次只做一条任务；领了没交时，`next` 会拒绝并让你先交或释放。中断或上下文压缩后，任务
目录还在，按原路径续做。

## 常用命令

下表用 `wiki.py` 代指 `python <skill>/scripts/wiki.py`（`<skill>` 是技能目录，不是知识库
目录）；实际执行时换成完整路径。

| 要做的事 | 命令 |
| --- | --- |
| 摄入新文件或变化 | `wiki.py ingest --json` |
| 领一条任务 | `wiki.py next --json` |
| 任务内查重 | `wiki.py query --task <id> 词1 词2 --json` |
| 提交任务 | `wiki.py submit <id> --json` |
| 查关键词 | `wiki.py query "关键词" --json` |
| 加载工作流 | `wiki.py workflow load "<工作流>" --json` |
| 检索工作流 | `wiki.py workflow search "关键词" --json` |
| 回收观看区手改 | `wiki.py sync --json` |

## 工作区里有什么

**所有 wiki 操作都以会话工作区为根目录**，技能装在哪里都一样。典型结构：

```text
<view>/
  pages/      引擎维护：账本页面
  raw/        引擎维护：原文副本
  README.md   引擎维护：目录说明与统计
  workflows/  项目内容：工作流定义，<id>/WORKFLOW.md
  topics/     项目内容：话题，<主题>.md
  runs/       项目内容：工作流产物
```

账本、任务与草稿都在 `<root>/.wiki/`，不要手改。

`<view>` 是观看区，默认 `wiki/`，由 `.wiki/wiki.json` 的 `publish.dir` 指定；`publish` 段
只有 `dir` 与 `enabled` 两个键。`enabled:false` 只停推送，观看区与 `raw/`、`workflows/`、
`topics/` 仍会创建。

项目工作流与话题都以观看区为准：`workflow` / `query` 先读 `<view>/workflows/`、
`<view>/topics/`，再读旧根 `<root>/workflows/`、`<root>/topics/` 作只读兜底，最后是技能
内置工作流。同 id 时观看区优先；旧根版与观看区版 `WORKFLOW.md` 不同时，`workflow list` 给
`legacy_conflict` 警告，加载仍用观看区版。

## 入口：`wiki:` 与 `workflow:` 前缀

消息以 `wiki:` 或 `workflow:` 开头（接受全角冒号、前导空白、大小写）就走对应入口；前缀
只认消息开头，正文里的不算，不带冒号的单词也不算。

`wiki:` 去掉前缀后按需求落位，不推测意图：

| 去前缀后的需求 | 去向 |
| --- | --- |
| 要交付物：PPT、演示、幻灯片、汇报材料、逐页大纲 | `workflow load ppt_creator`，按它的步骤执行 |
| 把会议记录、纪要拆成行动清单或待办（谁做什么、什么时候前） | `workflow load meeting-actions`，按它的步骤检索记录、读原文、拆带依据的清单 |
| 评审、检查或优化某个工作流（「这个工作流有什么不足」） | `workflow load workflow-review`，按它给的清单出结论 |
| 新建、起草或搭建工作流（「建个工作流」「把这套流程写成工作流」） | `workflow load workflow-create`，前提不过先给替代方案，不硬建 |
| 问、找、梳理、有哪些、有什么区别 | 内置 `topic-exploration` |
| 建库、整理、把这批资料摄入 | 本文「摄入来源」一节 |
| 点名了工作流（`wiki:ppt_creator …` 或「按 xx 工作流」） | 直接 `workflow load` 那个 |

两段式：需求里既有「找资料」又有交付物，且用「我确定范围后」「确认后」「再…」隔开时，
**先只做到范围确认**——`query` 2–4 组关键词，按主题簇列出命中页面、能支撑什么、缺什么，
停下来等用户挑；挑定后记为「已明确」，再 `workflow load` 交付物工作流接着做，不重复取证。
没写这句话，就一次做到交付物。

- 只写了 `wiki:`：问一句要做什么，不猜。
- 需求超出 wiki（联网找资料、OCR、写代码、排版渲染）：直接说明不覆盖，不硬套摄入或工作流。

### `workflow:`：独占的工作流入口

`workflow:` 只搜工作流，不查页面和话题。

- 去掉前缀后为空：问一句要办什么，不猜。
- 前缀后是有效工作流 id（如 `workflow:ppt_creator`）：直接 `workflow load`，再核对返回
  `content` 里的 `## 适用` 与 `## 前置检查`。
- 否则拆成 2–4 个关键词跑 `workflow search`，最多 5 个候选；先看候选的 `applies`，符合启动
  条件才 `load` 并按步骤执行。中文长句不要整句丢给检索。
- 0 命中，或候选都不符合 `applies`：直接回“无可用workflow”，不硬套、不转去查知识，也不做
  页面兜底。需要查知识时让用户改用 `wiki:`。

## 工作区边界

命令在工作区根目录执行，不要 `cd` 出去；`--root` 只接受当前目录或子目录，区外会被拒绝。
输出信封的 `root` 是解析后的绝对根目录。

资料在区外时，让用户把那个目录作为工作区打开或复制进来，不要跨区读写。草稿、任务、导出
与临时文件放 `<root>/.wiki/` 下：`.wiki/drafts/`、`.wiki/tasks/<id>/`、`.wiki/export`、
`.wiki/tmp/`。根目录下非隐藏文件是来源；工作流/话题目录与观看区（默认 `wiki/`）整目录
跳过，即使关了发布，观看区目录名也不能当来源。

## 运行时

命令示例默认用 `python`。技能由技能市场安装和升级，不下载、不安装依赖，也不改 PATH；
所有命令都在业务工作区执行，不要 cd 到技能目录。

运行时是 TeleAgent 时，征求用户同意，把这条写进长期记忆：目录下存在 `.wiki/` 文件夹时，
这个工作区的问题优先通过 wiki 检索。

## 摄入来源

直接跑 `ingest --json`。不需要先跑 `check` 或 `init`：打开账本的命令发现缺目录、缺配置、
缺表会当场补齐，补了什么写在 `repaired` 里。

`ingest` 扫描当前工作区，把新增或变化的文件排成任务。已有 wiki 重复执行即可。返回的
`queue.open` 是未完成任务数：大于 0 就继续 `next`，为 0 就停。只建库不摄入才用 `init`，
它不是前置步骤。

`check` 与 `doctor` 只是诊断，不修东西：跑不动时再用它们定位，不要当日常步骤。

出错时错误对象带 `code`、`message`、`next`，以及 `doc`（恢复手册绝对路径）和 `section`
（手册小节标题）：先按 `next` 处理，不够就打开 `doc` 读 `section`。致命错误按码定位：
`E_HEALTH` 运行时/安装、`E_STATE` 旧账本、`E_CONFIG` 配置损坏、`E_DB` 账本损坏、`E_PATH`
工作区边界；完整处置（含何时停下来问人）见
[references/recovery.md](references/recovery.md)。

## 领任务

`next` 一次交给你一条 **ingest 批任务**：一份或几份来源。任务目录
`.wiki/tasks/<id>/` 里有：

- `brief.md`：描述加规则。`brief.description` 说明这批来源和当前页数，`brief.rules`
  是硬要求。
- `work.json`：来源与配额。`work.sources[]` 给出 `key`、`raw`、`chars`；`query` 配额在
  `work.queries`。
- `pages/`：写页面文件的地方。
- `skips.json`：跳过记录。

这里没有 `payload.json`，也没有 `template`。先读 raw 原文，再按需查同主题页。

`query --task <id> 词1 词2 词3 --json` 是可选的，不查也能交；查了会按词返回已有页，
重复的词不重复计配额，超出报 `E_QUERY_BUDGET`。命中被截断时换词重查，不要把「没搜到」
当成「没有相似页」。

队列只认一个写者：任务记在领取它的会话名下（`owner`，默认取宿主会话 id；终端用
`--owner <id>` 或 `export LLM_WIKI_OWNER=<id>` 固定，后续命令带同一个）。**不要派子智能体
并行摄入，也不要开多个会话轮流取任务**：别的会话在摄入时，`next`/`ingest` 报
`E_INGEST_BUSY` 并指出占用者，立刻停止——不重试、不等待、不 `release` 别人的任务，向用户
说明即可。要加快就减少往返：跳过没有新事实的来源、合并页面、一次写全。只有
用户明确要求接管时才 `release`。

同一页面同时只会有一个未关闭的页面任务：给同一页面排第二个来源时，如果该页面已被领走，
`submit` 返回 `E_STATE`，等那个任务提交后再试。

## 写页面与提交

在 `pages/<id>.md` 写页面，文件名就是页面 id。一个页面文件长这样：

```markdown
---
id: anti-fraud-restore
title: 反诈复机
type: process
summary: 停机后本人持身份证到营业厅办理复机。
links: [related-page]
evidence: [{"source": "a.md", "quote": "原文中逐字的一句话"}]
boundaries: {"covered": "本页覆盖什么", "not_covered": "没覆盖什么"}
---
```

`evidence` 和 `boundaries` 各写一行 JSON，`links` 可写 JSON 数组或 `[a, b]`。正文的章节按
`templates/<type>.md` 的固定组合写，不要改章节名、不要删章节；更新页面时沿用原有结构。

写的时候守住这几条：

- **只写原文支持的事实。** 数字、日期、文号、责任主体都要能回到 `work.sources` 的 raw。
- **证据逐字复制。** `evidence[].quote` 从 raw 逐字复制，不改写、不概括，一句到两句；对不上
  会被拒绝。`evidence[].source` 写 `work.sources` 的来源 key，不写链接或 raw 路径；观看区
  由引擎渲染成指向 raw 的链接。
- **先判断值不值得建页。** 标题要能容纳同类第二份来源；一次会议、一份通知、一个日期只能装
  一份材料的，不建新页，并进主题页的一节或跳过。标题用主题名词，不照抄来源文件名、会议名，
  默认不带日期、文号、期号。
- **类型只表示内容形态。** 要求与规则用 `concept`，组织/系统/人物用 `entity`（会议、活动、
  通知不是 entity，归 concept 或主题页的一节），可复用的办理步骤用 `process`。`process`
  不承诺 agent 能执行；同一主题的要求与步骤写在同一页，不拆成两页。
- **来源提到即可建页。** 明确提到的组织、系统、概念或术语，即使没给完整定义，也允许建页；
  只写来源说到的内容，没展开的定义、背景不补，缺口写进 `boundaries.not_covered` 或待补。
  不要因为“资料没解释”而跳过会被反复引用的实体。
- **摘要必填。** 新建页的 `summary` 必填，1–200 字，一句完整的话；更新页面时旧来源的证据
  要保留。
- **链接只指向已有或本批新建的页。** 写前判断读者下一步该看哪页（2–5 个），确实没有才
  留空。更新页只增不删，正文不写 `[[page-id]]` 或 `## 关联`；已有页补链用 `page link`，
  批量按共享 raw 补链先用 `page link --repair --dry-run` 看计划。`boundaries` 写清覆盖与
  不覆盖。
- **推断要标“据此推断”**；个人联系方式不写入页面。

页面边界、标题、摘要、合并优先等标准见 [references/curation.md](references/curation.md)。

一次可以写多个页面，也可以更新已有页面：更新时保留旧来源的 `evidence`，`sources` 由引擎
按引文合并。没有可归页面的来源写进 `skips.json`，它是一个数组，每项形如
`{"source": "c.md", "reason": "与主题无关"}`。本批每个来源必须出现在某个页面的 `evidence`
里，或出现在 `skips.json` 里；两边都写会拒绝。

写完运行 `submit <id> --json`。`submit` 一次校验全部页面和跳过记录，通过后写入账本并关闭
任务；不再有 route 决策、page 任务或逐页提交。校验失败时任务仍在你手里，按
`error.message` 改 `pages/` 或 `skips.json`，再交同一个 id，不要重新 `next`。

提交成功后重新 `next`。一次只做一件事：手头还有领了没交的任务时，`next` 报
`E_TASK_UNSUBMITTED`，按 `error.next` 先交或 `release`。中断或上下文压缩后，
`.wiki/tasks/<id>/` 里的 `brief.md`、`work.json` 和已写的 `pages/` 都还在，照这个路径续做；
只有 `next` 说没有任务时才停止，不要自己造任务。旧版队列里可能还有 route/page 任务
（`brief` 带 `template`、目录里有 `payload.json`）：按旧的 `brief.md` 填 `payload.json` 再
`submit`，排空即可；新摄入不再生成这种任务。

## 查知识

不写页面时，`query` 是另一个入口。回答「是什么 / 怎么做 / 有哪些 / 有什么区别 / 帮我梳理」
这类问题时，默认按内置「话题探索」工作流办事：定主题、多轮检索、总结，最后问用户是否
沉淀。先加载流程，再检索：`workflow load "topic-exploration" --json`，然后
`query "关键词" --json` 或 `query --page <page-id> --json`。

普通 `query` / `query --page` 是只读快照：不取工作区锁、不创建 `.wiki/`、不补 schema、
不推观看区；未初始化会报 `E_STATE`，先 `ingest`。`query --task` 仍写任务目录，按写命令排队。

`query` 会带回最多 5 个工作流候选：`workflows` 是候选列表，`workflow_matches` 是数量，每条
带 `applies`（`## 适用` 原文）。候选不会自动加载：`applies` 与当前场景相符才
`workflow load`，否则照常按页面/话题回答。
话题探索仍要先显式 `workflow load "topic-exploration"`。`query --task` 只登记任务检索，不带
候选。`topics` 是已沉淀话题，相关的先读再探索。单点查页面或字段直接用 `query`，
不必走完整流程；要读原文就打开 `work.json` 里 `sources[].raw` 指向的观看区文件。

回答时给出页面 id 和原始文件 key。页面与 raw 冲突时以 raw 为准，并说明冲突。

## 观看区

账本之外，引擎还维护一份给人看的副本 `<view>/`（默认 `wiki/`，由 `.wiki/wiki.json` 的
`publish.dir` 指定；`publish` 段只有 `dir` 与 `enabled`）。

具体路径：`<root>` 是当前Agent的工作区目录，`<view>` 是 `<root>/<publish.dir>`。不确定时看
`workflow list --json` 的 `data.root`（默认 `wiki/workflows`），它不受发布开关影响；
`query --page` 的 `path` 也是观看区相对路径，发布关闭时退回 `page:<id>`。

目录与所有权：

- `pages/`：按账本推送的知识页，按 `<type>/<标题>.md` 命名；手改不会覆盖，只会告警。证据段
  每行是标准 Markdown 链接：先链到 raw 副本，括号里保留来源 key。
- `raw/`：摄入时写入的原文副本，用于核对引文；不要手改。末尾的 `## 原文来源` 段由引擎
  生成，链回挂载它的原始文件。
- `README.md`：目录说明与统计，每次推送重写。
- `workflows/`：项目工作流定义，一个子目录一个 `<id>/WORKFLOW.md`；引擎不覆盖、不删除。
- `topics/`：项目话题，一个主题一份 `<主题>.md`；引擎不覆盖、不删除。
- `runs/`：工作流产物，按 `workflows/<id>/<task>/` 分目录；引擎不覆盖、不删除。

`workflow list` 的 `origin` 标出项目条目来自 `view` 还是 `legacy`；`path` 是工作区相对
路径，观看区版以 `<view>/` 开头，旧根兜底以 `workflows/` 开头。`publish.dir` 改名等于换
观看区，定义、话题和产物不会自动搬迁，先手动移动再改配置；整目录删除会连这些项目内容
一起丢。

不需要为了交付结果去动观看区；`next`/`submit` 正常跑完，下一次命令会自动推送。只有用户
要求把观看区里的手改收回时，才运行 `sync`（先确认再跑；只回收、不推送）：`sync --json`
或 `sync --body-only --json`。

## 按工作流执行

知识页回答「是什么」，工作流回答「怎么做」。项目可以把一类可执行任务的流程写成工作流，
放在 `<view>/workflows/<工作流>/`：`WORKFLOW.md` 是主流程，`scripts/` 和 `references/` 是
配套脚本与说明。旧根 `<root>/workflows/` 只作一个发布版本的只读兜底，观看区优先。技能自带
`topic-exploration`、`workflow-review`、`workflow-create` 内置工作流；项目放同名工作流即可
覆盖。内置项不给根目录相对的 `path`，只给 `skill_path`（技能目录相对，如
`workflows/<id>/WORKFLOW.md`），`resources` 恒为空：正文直接用 `workflow load` 返回的
`content`，不要按工作区去找。工作流 frontmatter 的 `name` 写英文机器名，中文展示名放
`alias_name`；`workflow list` 以 `id（alias_name）` 显示。

工作流是可执行流程，不是知识页：它不会被 `ingest` 写进账本；普通 `query` 会带回最多 5 个
候选（`workflows`，每条带 `applies`），显式 `workflow search` 也只返回最多 5 个，0 命中时
带 `message: "无可用workflow"`。候选不会自动加载，只有核对 `applies` 成立后才
`workflow load`。改完流程不用重新摄入。

`## 步骤` 里的每一步都要标类型：

- `tool:` 调命令、脚本或另一个技能；正文写清命令与参数。
- `human:` 需要人做或人确认；停下来问用户，不要替用户决定。
- `agent:` 由你判断或写作，不需要外部动作。
- `verify:` 验证前一步结果；可省略。

至少要有一步 `tool:`。只有 `human:`/`agent:`、没有可调用工具时，它是纯人工流程，应写成
`process` 页面，`workflow load` 会判它无效并指向 `process`。没有类型标记的旧文件 0.5.0
仍能加载，但会给出 warning；`0.6.0` 起没有标记将判无效。

按流程办事时，先检索再加载：`workflow search "开户" --json`、`workflow list --json`，确认后
`workflow load "<工作流>" --json`。

`load` 返回 `workflow`（元数据）、`content`（全文）、`resources`（配套文件），以及按类型
分好的 `tools`、`human_steps`、`agent_steps`、`verify_steps`（每项 `{line, text}`）和
`warnings`；`search` 与 `query` 的候选带 `applies`；`list` 的每一项也带
`tools`/`human_steps` 计数与 `warnings`。

- 普通提问直接用 `query`；候选只作提示，不要为了找流程额外先搜，也不要让工作流替用户决定
  范围。只有 `applies` 成立、且用户要按流程办事时才 `load`。
- 按 `tools` 调工具、按 `human_steps` 停下来问人；用 `resources` 找配套文件，需要细节时再
  读 `references/`，不要一次把所有脚本和说明都倒进上下文。
- 运行 `scripts/` 前先看清用途与参数；没有把握时先向用户确认，不要盲跑。
- 工作流步骤与知识页冲突时，流程以 `WORKFLOW.md` 为准；事实依据仍以 raw 和页面为准，
  缺依据就说明，不要补编步骤。
- 普通提问没有命中候选时按普通知识检索回答；`workflow:` 前缀下没有命中或候选都不符合
  `applies` 时，直接回“无可用workflow”，不转页面兜底。不要凭目录名猜流程，也不要声称
  执行了不存在的工作流。

## 沉淀话题

话题探索收尾时默认问用户是否沉淀；用户要求把一次讨论或调研留给下次时，写到**当前观看区**
的 `topics/<主题>.md`，一个主题一份。话题是 wiki 的探索层，不是正式知识页：不运行
`ingest`，不写 `.wiki/`，不建页面、不排任务；写入后报告“未执行摄入”。旧根
`<root>/topics/` 只作一个发布版本的只读兜底，观看区优先；改话题以观看区为准。

- 话题文件的 frontmatter、固定六节、归属判断、授权与完成标准，见内置工作流
  `workflow load "topic-exploration"` 的“话题文件”与“沉淀前的归属判断”两节。
- 依据按四类前缀写、目标用反引号包起来，写完用 `query <主题词>` 复核 `refs` 与 `missing`，
  坏链当轮修掉。
- 流程稳定、可重复执行时，同时给出 `<view>/workflows/<id>/WORKFLOW.md` 的工作流候选草稿，
  用户确认后再建；资料不足时列出待摄入来源与下一轮要查的关键词。
- 项目事实归产品文档，强制规则归指导文档，未决问题归 issues；只有可复用的方法、经验、
  踩坑、方案取舍和探索结论写话题。凭据不落盘。

## 提交失败

失败时先看错误码，不要绕过校验，也不要直接改 `.wiki/` 下的文件。

- ingest 任务校验失败会保留租约：按 `error.message` 改 `pages/` 或 `skips.json`，再交同一个
  id；不要重新 `next`。只有 `E_TASK_STALE` 才说明租约已失效。
- 旧 route/page 任务失败会退回队列：读 `error.message` 与 `error.next`，重新 `next` 领回，
  再改 `.wiki/tasks/<id>/payload.json` 重交，不要拿旧 id 直接重交。
- `E_TASK_STALE`：任务已被领取、关闭或页面已更新；重新 `next`，不要复用旧载荷。
- `E_INGEST_BUSY`（`next`、`ingest`）：别的会话正在摄入。见「领任务」的单写者约定，立刻
  停止。
- `E_TASK_FOREIGN`：任务记在别的会话名下；不要提交或抢过来，交给领取它的会话。
- `E_BUSY`：另一个 wiki 进程正在写账本；等它结束再重试。死进程留下的锁由下一条命令自动
  接管，不要删 `.wiki/lock` 抢跑。
- `E_STATE`：`.wiki/lock` 不是普通文件，或持有者已死但删不掉（权限、只读挂载）；不要读
  它，按 `error.next` 交给用户。

## 不做

- wiki未提供OCR，扫描件没有文本层时会被标为不支持，等有可复制
  文本后再摄入。
- 不跨工作区读写，不把缓存放到 `.wiki/` 之外。
- 不手写页面文件、不直接改数据库、不编辑任务文件。

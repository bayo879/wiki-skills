# 验证记录

本文件记录当前文件优先版本与历史版本的实测结果，用于交付验收与回归对照。
数字来自实际命令输出，不是估算。

> 历史说明：以下 2026-11-19 之前的验收记录保留当时口径。`publish.topics`、
> `publish.workflows` 与“首次投放”行为已于 2026-11-19 移除，相关旧段落只作历史对照。

环境：macOS，Python 3.15.2（项目基线 3.12），SQLite 3.54.1，pdftotext 25.11.0（Poppler）。没有安装
`pypdf`，PDF 全部走 `pdftotext` 分支。

## 2026-11-30 文件优先重构验收

当前验收入口为 `python3 -B tests/selftest.py --json`，覆盖清单、直接页、来源指纹、覆盖与 skip、
只读查询、CLI、解析和依赖隔离。以下旧记录仅供历史对照，不代表当前功能或测试数量；
SQLite、任务与观看区已移除，旧协议不兼容、不自动迁移。

独立审阅曾发现写目标软链接可覆盖资料、损坏 Office 异常中断批处理、未引用 raw 漏检、
方括号来源名证据无法表达，现均有专门回归。受管 raw/清单写入拒绝软链接别名；
来源失败按源隔离；完整性检查不依赖知识页存在；普通正文链接由作者维护，不在机械解析范围。

- 统一自测：59 项文件契约 + 17 项解析 + 24 项依赖测试，合计 100 项通过；`git diff --check` 通过。
- 独立定向复审：已发现的四类阻塞全部关闭；额外五类写目标软链接探针通过。
- 技能只读应用复演：新增资料、保留用户手改、同主题更新与来源丢失场景通过；该复演不执行命令。

依赖套件包含 mock 安装，不构成真实依赖安装或真实 LibreOffice/PDF 转换验收；
单写者不提供并发安全承诺，语义完整性仍需人工核对。

## 历史记录

| 页面 | 时段 | 内容 |
| --- | --- | --- |
| [2026-11-15 至 11-18](verification/2026-11-15-18.md) | 11-15 ~ 11-18 | 任务信息面、更新页、自检门禁、场景能力、话题探索、显式检索、场景目录改名、`next` 两则、账本自愈、工作流改名与目录统一 |
| [2026-11-18 至 11-19](verification/2026-11-18-19.md) | 11-18 ~ 11-19 | 自测 281/281 与真实语料等五项检查、话题目录改名、内置工作流 `skill_path` |

最新的两条复跑留在本页。

## 2026-11-19 内置工作流路径改为 skill_path 后复跑

内置工作流不再使用 `builtin/` 展示标签，也不给根目录相对的 `path`/`main`，改给技能目录相对的
`skill_path`（`workflows/<id>/WORKFLOW.md`）；项目工作流保持 `path`（目录）与 `main`（主文件）。
复跑 `python3 -m py_compile skills/llm-wiki/scripts/*.py` 通过；
`python3 tests/selftest.py`：294/294 通过，退出码 0。检查点：

- `workflow list` 六个工作流：三个项目项带 `path`/`main`，三个内置项只有 `skill_path`、
  `resources` 为 0，文本行打印 `skill_path:` 而不是 `path:`；
- `workflow load workflow-create` 的 `data` 顶层没有 `path`/`main`，`skill_path` 为
  `workflows/workflow-create/WORKFLOW.md`；`workflow load ppt_creator` 仍返回
  `path: workflows/ppt_creator/WORKFLOW.md`；
- `workflow search 工作流 评审` 与 `query 工作流` 的候选按来源二选一给 `path` 或
  `skill_path`，内置项不再出现 `builtin/` 前缀。


## 2026-11-19 工作流与话题定义收进观看区后复跑

项目工作流与话题改为从观看区读取，旧根目录只作只读兜底；任务产物移到
`<view>/runs/workflows/`。复跑 `python3 -m py_compile skills/llm-wiki/scripts/*.py` 通过；
`python3 tests/selftest.py`：328/328 通过，退出码 0。检查点：

- 观看区定义优先：`<view>/workflows` 与 `<view>/topics` 命中时 `origin=view`，同 id 不再用
  旧根版本；旧根独有项 `origin=legacy`，`workflow list` 人类行标 `[legacy]`；
- 同 id 两边 `WORKFLOW.md` 不同时，`workflow list` 带 `legacy_conflict`/`legacy_path` 并
  打印“观看区版本生效”，`workflow load` 仍返回观看区正文；
- `query` 同时命中观看区话题与工作流，`publish.dir="kb"` 时路径以 `kb/` 开头；`sync` 不再
  投放或覆盖 `workflows/`、`topics/`；
- `ensure_publish` 在 `enabled:false` 时仍建 `<view>/workflows`、`<view>/topics`；`runs/`
  不在推送时创建。

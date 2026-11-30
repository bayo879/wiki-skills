# AGENTS

本页是开发指导索引，不汇总全部事实。产品入口见 [README](README.md)。

## 硬性约束

不拿开发目录当 wiki 测试场：ingest、skip 以及旧版任何写状态命令不得在仓库根验证。
一律使用 [统一自测](tests/selftest.py) 的临时工作区或另起临时目录；测试代码进 tests/，
一次性探针和语料留临时目录。细则见[维护规则](docs/agent/maintenance.md)。

## 按主题读取

- 边界与用户已定方向：[开发决策](docs/agent/development-decisions.md)。
- 改引擎：[布局](docs/agent/engine.md)、[数据](docs/agent/engine-data.md)、
  [文件不变量](docs/agent/engine-invariants.md)、[协作与中断](docs/agent/engine-task-invariants.md)。
- 命令与字段：[CLI](docs/readme/cli.md)。
- 工作流：[产品说明](docs/readme/workflows.md) 与[步骤实现](skills/zj-doc-wiki/scripts/workflow_steps.py)。
- 话题：[话题说明](docs/readme/topics.md) 与[内置探索流程](skills/zj-doc-wiki/workflows/topic-exploration/WORKFLOW.md)。
- 技能、文档和提交：[维护规则](docs/agent/maintenance.md)；改完同轮检索核实。

## 概念边界

知识库本体是 wiki/raw 与 wiki/pages 的 Markdown，清单只记来源与处理事实；agent 直接编辑页面。
话题是 wiki/topics 的探索记录，不是正式知识页，不走摄入或页面证据检查。
项目工作流只从 wiki/workflows 读取；仓库根 workflows 是示例，不是运行时入口，也不再旧根兜底。
开发事实、持续指导、未决问题分别归产品文档、docs/agent、docs/issues，不塞进知识页或话题。
过程 spec/plan 不提交。全局 wiki-sources 是跨项目素材约定，与本项目 wiki 层级无关。

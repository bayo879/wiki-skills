# 技能与契约维护

通用文档规则见全局指导，本页只记录项目同步范围。

## 定义与同步

- 命令、信封、字段、退出码：以 [CLI 契约](../readme/cli.md) 为产品定义，对照
  [命令实现](../../skills/zj-llm-wiki/scripts/cli/__init__.py) 和文件契约测试维护。
- 技能首页面向没有技术背景的使用者，重点说明能做什么、处理过程、完成范围与异常；
  不展开代码、命令和内部字段。agent 执行细节通过[操作手册](../../skills/zj-llm-wiki/references/operations.md)
  引入，整理规则见[整理标准](../../skills/zj-llm-wiki/references/curation.md)；页面示例只在
  [模板目录](../../skills/zj-llm-wiki/templates/) 按类型维护。
- 解析依赖与边界：[解析说明](../../skills/zj-llm-wiki/references/parsing.md)；恢复步骤只在
  [恢复手册](../../skills/zj-llm-wiki/references/recovery.md) 定义。
- 工作流和话题：[工作流](../readme/workflows.md)、[话题](../readme/topics.md)；改行为同时检查
  内置流程、步骤解析、检索测试，不能残留旧根兜底或观看区发布约定。
- 内部布局与数据不变量：[引擎](engine.md)、[数据](engine-data.md)、[不变量](engine-invariants.md)。
- 已定方向：[决策](development-decisions.md)；过程 spec/plan 留本地，不作为正式产品入口。

命令或文件格式变化时同步 README、技能及受影响 references、模板、产品说明和测试；不复制
多份详细定义。description 只描述触发场景，不塞执行循环；技能应自包含，不要求安装用户读取仓库 docs。

## 验证

```bash
python3 -B tests/selftest.py --json
```

统一入口运行 `tests/test_file_*.py`，不再调用已删除的技能目录测试。新增行为先补失败用例再改实现。
所有写状态验证必须在 tempfile 临时工作区；不要在本仓库根执行 ingest、skip 或任何旧版写入命令。
测试代码进 tests/；一次性探针与语料放临时目录。依赖安装在测试中 mock，不误报为真实联网验证。

改已有文字优先 edit，整文重构才 write；同轮检索核实。Markdown 达 1000 行或 12000 字符时
按主题与读取场景拆分，不把此阈值套到代码模块。行为改动与文档同次提交，未授权不提交。
不提交 .wiki、__pycache__、本地语料、过程计划；Git 是用户的版本策略，不是运行时前提。

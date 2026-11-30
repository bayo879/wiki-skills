# 引擎内部

对象是 [scripts](../../skills/zj-llm-wiki/scripts/)；无数据库或任务状态机。

## 职责

- wiki.py：Python 版本检查和 CLI 转发，不做兼容导出。
- cli/__init__.py：参数、调用、统一输出与退出码。
- manifest.py：清单 schema/字段校验、稳定 raw 路径和原子保存。
- catalog.py：扫描、内容指纹、增量解析、raw 写入、来源失踪/失败记录。
- ingest.py/documents.py：文本提取；dependencies.py/parser_worker.py：隔离依赖与子进程解析。
- pages.py/frontmatter.py：直接读取 Markdown；简单 frontmatter 与单行 JSON 结构字段，不是完整 YAML。
- validation.py：只读结构、引用与逐字证据检查。
- coverage.py：由当前文件和清单即时计算覆盖，记录当前 raw 摘要的 skip。
- search.py：文件扫描检索，页面/raw/话题/工作流分组，诊断与结果并存。
- workflows.py/workflow_steps.py/topics.py：项目优先内置流程、步骤分类与话题引用。
- workspace.py/util.py/errors.py/runtime.py：边界、原子写入/摘要、错误、运行时基线。

数据见[清单与页面](engine-data.md)，检查规则见[文件不变量](engine-invariants.md)，
协作边界见[单写者与中断](engine-task-invariants.md)。

## 改动检查

改字段先补临时工作区测试，同步 CLI、模板、技能与产品说明。读命令不能通过“确保目录存在”
隐式写盘；坏页不能导致其他可读页全部失联。清单不能加入页面正文或变相重新引入队列。
工作流修改要核对项目覆盖、内置可加载、资源边界与四类步骤；普通 query 只给候选。
新增模块按职责拆分，不因代码行数机械拆文件。

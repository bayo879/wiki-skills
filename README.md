# llm-wiki

把本地资料整理成可检索、可追溯的 Markdown 知识库。交付物是
[浙江-知识库wiki](skills/zj-llm-wiki/SKILL.md)，要求 Python 3.12+，没有服务端或构建步骤。
现代 Office 使用标准库解析；PDF 和旧格式按需检测、安装解析依赖。

**Markdown 文件就是知识库本体。** Python 负责扫描、解析、指纹、检索和只读检查；agent 读原文、
匹配已有主题后直接编辑知识页。不使用 SQLite、任务队列、提交载荷或观看区发布。

## 使用

在 agent 中选择存放资料的工作区，说“整理这些资料”或“更新知识库”；已有知识库直接提问。
`wiki:` 可显式指定知识需求，`workflow:` 只检索和执行适用的已有工作流。

下文 `<skill>` 是安装后的技能目录。在资料工作区执行，不在本仓库根做写入验证：

```bash
python3 <skill>/scripts/wiki.py ingest --json
python3 <skill>/scripts/wiki.py context
python3 <skill>/scripts/wiki.py status --json
python3 <skill>/scripts/wiki.py query "关键词" --json
python3 <skill>/scripts/wiki.py check --json
python3 <skill>/scripts/wiki.py workflow list --json
```

`ingest` 只提取原文；只读 `context` 提供待整理来源、页面目录和已知引用。agent 按[整理标准](skills/zj-llm-wiki/references/curation.md)阅读、合并与复核，新来源与更新来源共用流程。
无新增事实的来源可记录当前摘要和理由的 `skip`。最后运行 `check` 与 `status`：检查通过、无来源异常、
`complete=true`，且 `pages` 不为 0、`warnings` 为空，才可报告本轮已知资料处理完成。
`complete` 只表示机械条件成立：全部来源都被 skip 时它依然为 true，但那不叫整理完成。
这不是全文语义覆盖证明。

完整参数、输出字段和退出码见 [CLI 契约](docs/readme/cli.md)。

## 数据与边界

```text
wiki/raw/               ingest 维护的提取原文（不是原始 Office/PDF 文件）
wiki/pages/             agent 和用户直接维护的知识页，修改立即生效
wiki/workflows/         项目工作流，可覆盖同 id 内置工作流
wiki/topics/            经用户同意保存的探索记录
wiki/runs/              工作流中间结果与交付物
.wiki/manifest.json     来源指纹、解析状态、skip 事实与解析配置
.wiki/deps/             隔离 Python 解析依赖
.wiki/tmp/、drafts/      临时产物与草稿
```

- `wiki/` 与隐藏路径不作为来源扫描；工作流与话题不需要摄入。目录按需创建，查询不初始化状态。
- 页面需要稳定 id、摘要、边界、来源正文指纹和逐字证据；支持 concept/entity/process。
- 来源变化会使相关页过期；失败、超限、缺失时保留旧 raw 与页面并报告异常，不自动删除资产。
- 默认文件上限 50 MB、提取正文上限 4,000,000 字符；截断是异常，不能当全文处理完成。
- 不 OCR、不上传资料、不运行宏；复杂表格、扫描页和公式缓存需要人工核对。
- 缺依赖可能访问包源或调用已有系统包管理器；可在清单配置关闭自动安装。详见
  [解析边界](skills/zj-llm-wiki/references/parsing.md)。不安装 Python 本身、不改 PATH、不自行提权。
- 所有读写限制在当前工作区，`--root` 只允许当前目录或子目录。单写者约定，不提供并发协调。
- 不迁移旧 SQLite 库、不自动创建或提交 Git。备份应同时覆盖源文件、`wiki/` 和 `.wiki/manifest.json`。

## 其他入口

- [可执行工作流](docs/readme/workflows.md)、[话题沉淀](docs/readme/topics.md)
- [设计原则](docs/readme/design-principles.md)、[故障恢复](docs/readme/recovery.md)
- [开发指导](AGENTS.md)、[验证记录](docs/agent/verification.md)
- 未决问题位于 `docs/issues/`。

## 开发验证

```bash
python3 -B tests/selftest.py --json
```

统一入口运行 `tests/` 下的文件优先契约测试；涉及知识库写入的测试使用临时工作区，不会拿开发目录当知识库。
过程设计和计划留在本地，不提交。Rust 实现已归档于 `rust-archive-2026-11-13`。

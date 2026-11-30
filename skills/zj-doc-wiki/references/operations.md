# 执行操作手册（供 agent 按需读取）

用户不需要运行命令。技能首页面向普通使用者；本手册保存执行入口与技术细节。
下方 `<skill>` 替换为当前技能安装目录。Python 要求 3.12+。

## 入口与常用命令

```bash
python3 <skill>/scripts/wiki.py ingest --json
python3 <skill>/scripts/wiki.py status --json
python3 <skill>/scripts/wiki.py check --json
python3 <skill>/scripts/wiki.py query "关键词" --json
python3 <skill>/scripts/wiki.py skip "资料.txt" --raw-digest "<当前摘要>" --reason "无新增事实" --json
python3 <skill>/scripts/wiki.py workflow list --json
```

`--root` 只能指向当前工作区或其子目录。普通查询、状态和检查只读。
没有 init、next、submit、sync，不初始化 SQLite、不领取任务、不维护观看区。

## 按需求执行

- 建库、初始化或更新：先确认资料范围，阅读[整理标准](curation.md)，执行摄入与整理，
  不停在生成 raw。处理 pending_sources、stale_pages；读原文、检索同主题页并读旧页，
  再直接新建或编辑知识页，保留用户仍有效的手改内容，不盲目整页覆盖。
- 普通提问：直接 query，不重新摄入。综合知识探索先加载内置 topic-exploration，核对页面和
  raw 后回答并给出处；未命中明确说缺依据。保存话题先取得用户同意。
- `workflow:`：只搜索/加载适用工作流，不擅自转知识问答；候选不是执行授权。
  详见[工作流与话题](workflows.md)。
- 写页后运行 check 和 status。失败、缺失、截断、过期或仍待整理时，不宣称完整；
  说明影响和下一步。恢复见[恢复手册](recovery.md)。

页面模板：[概念](../templates/concept.md)、[对象](../templates/entity.md)、
[流程](../templates/process.md)。字段与证据要求统一在[整理标准](curation.md)定义。

## 文件分工

- `wiki/raw/`：提取原文的稳定副本，由摄入维护，不把手改当新来源。
- `wiki/pages/`：知识页，由 agent 直接编辑，保存后即可读取。
- `wiki/workflows/`、`wiki/topics/`：项目工作流和探索记录。
- `wiki/runs/`：工作流产物。
- `.wiki/manifest.json`：来源指纹、解析器、状态与 skip 事实，不保存第二份页面正文。
- `.wiki/tmp/`、`.wiki/drafts/`：临时文件和草稿；`.wiki/deps/`：解析依赖。

完成须 check 无 errors、status.complete=true，且人工确认本轮来源已充分整理；
机械覆盖不代表全文语义完整。Git 提交、回滚与版本策略由用户决定，不自动初始化或提交。
具体格式、依赖安装与限制见[解析说明](parsing.md)。

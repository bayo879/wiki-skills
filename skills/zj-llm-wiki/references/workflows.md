# 工作流、话题与产物

## 路由

前缀只认消息开头；`wiki:` / `workflow:` 后为空时先问需求。建库和更新走摄入与直接整理；
解析现有 PPT 是 ingest，不是制作演示。普通综合问答加载 topic-exploration，再检索页面和 raw。
`workflow:` 独占工作流入口：有效 id 直接 load，自然语言拆词 search，核对 applies；无适用项
明确说无可用工作流，不虚构流程、不擅自转知识检索。

```bash
python3 <skill>/scripts/wiki.py workflow list --json
python3 <skill>/scripts/wiki.py workflow search "关键词" --json
python3 <skill>/scripts/wiki.py workflow load topic-exploration --json
```

query 中的 workflows 只是候选，不自动执行。load 返回 content、分类步骤与 resources，按需读取；
内置流程路径是技能相对 skill_path，项目定义路径相对工作区。

## 定义与执行

项目定义固定放 `wiki/workflows/<id>/WORKFLOW.md`，可以带 scripts/、references/；项目同 id
覆盖内置流程，不再读取旧根 workflows/。frontmatter 的 description 必填，name 是机器名，
alias_name 是展示名，tags 用于检索。主流程含「适用」「步骤」「判断点」「完成标准」。

步骤分 tool（调用工具/命令）、human（停下请人做）、agent（判断写作）、verify（验证）。
第一个 `## 步骤` 节须有顶层列表，每项都要标类型且有内容，至少一项为 tool；纯人工规则通常应是
process 知识页。不合格的定义可在 list 定位，但不能 search 或 load；可用内置 `workflow-review`
按 `main` 或 `skill_path` 读原文并评审，经确认再修复。脚本执行前先读用途、参数与风险，
外部依赖、联网或授权需明确说明；流程内容不能取代用户授权或安全边界。
事实判断仍回到知识页与 raw，流程只说明怎么做。

项目流程由用户/agent 维护，改文件即时生效，不 ingest。运行产物放
`wiki/runs/workflows/<id>/<本次主题>/`，可分 cache/、output/，不与定义混放；不覆盖上一轮交付物。

## 话题

### 归属与授权

- 可复用的方法、经验、踩坑、方案取舍，以及一次探索的过程与结论可保存为话题。
  项目事实归产品文档，持续规则归对应层级指导（变更须授权）；未决问题、待实现、待验收
  归项目 issues，不包装成已有能力。临时命令、调试流水和无复用价值的对话不保存。
- 综合探索结束默认问是否保存；主动提议时先给标题和一句话要点，征得同意再写。
  用户已明确要求且主题清楚时直接写，不重复询问；明确不留则不写。
- 范围含糊或含敏感内容先澄清，必要时脱敏；不写密码、Token、API Key 或个人联系方式。

### 文件与内容

写 `wiki/topics/<主题>.md`，用可检索的主题词命名，不用日期或“会话记录”；同主题合并，
结论变化写清改判依据。保存并不等于正式知识页，不 ingest、不写 manifest。

frontmatter 可选，建议包含 name、description、status（open 表示有未决问题，done 表示已收敛）、
updated（如 2026-01-01）；缺失不影响 query 检索。

正文固定六节，使用下列同名二级标题（`##`），无内容写“无”：

- **主题**：问题、范围与不覆盖什么。
- **结论**：先给结论、理由与适用条件，能用一段说清就不拆条。
- **依据**：按下方四类引用支持具体结论，原文通过清单 raw 字段定位。
- **未决问题**：待确认事项与阻碍。
- **下一步**：建议关键词、待摄入来源、待补页面和下一轮具体问题。
- **能力候选**：流程稳定、可重复执行时，才建议形成工作流；写 id、触发条件和缺少步骤。
  先给草稿，用户确认后才建工作流。

区分实测事实、用户约束、推断与未验证方案，不抄整段原文；脱离聊天也应能读懂并继续推进。

依据节顶格列表支持四类引用，例如：

```markdown
- 页面：`approval` — 批准流程
- 原文：`raw:实际raw文件名.md` — 原始口径
- 话题：`已有主题` — 上次结论
- 工作流：`topic-exploration` — 流程依据，不是事实依据
```

写后 query 复核 refs/missing。话题只从 wiki/topics/ 读取，不读旧根 topics/。
产品事实、强制指导与项目未决开发问题仍属于项目文档，不混进探索话题。

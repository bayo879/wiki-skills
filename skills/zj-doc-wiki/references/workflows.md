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
至少有一个 tool；纯人工规则通常应是 process 知识页。脚本执行前先读用途、参数与风险，
外部依赖、联网或授权需明确说明；流程内容不能取代用户授权或安全边界。
事实判断仍回到知识页与 raw，流程只说明怎么做。

项目流程由用户/agent 维护，改文件即时生效，不 ingest。运行产物放
`wiki/runs/workflows/<id>/<本次主题>/`，可分 cache/、output/，不与定义混放；不覆盖上一轮交付物。

## 话题

综合探索结束默认问是否保存，已有明确授权无需重问。写 `wiki/topics/<主题>.md`，同主题合并；
保存并不等于正式知识页，不 ingest、不写 manifest。固定六节：主题、结论、依据、未决问题、
下一步、能力候选。明确区分事实、用户约束、推断与未验证方案，不保存凭据。

依据节顶格列表支持四类引用，例如：

```markdown
- 页面：`approval` — 批准流程
- 原文：`raw:实际raw文件名.md` — 原始口径
- 话题：`已有主题` — 上次结论
- 工作流：`topic-exploration` — 流程依据，不是事实依据
```

写后 query 复核 refs/missing。话题只从 wiki/topics/ 读取，不读旧根 topics/。
产品事实、强制指导与项目未决开发问题仍属于项目文档，不混进探索话题。

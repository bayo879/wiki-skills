# 可执行工作流

工作流描述怎么执行，不充当事实来源。项目定义在 wiki/workflows/<id>/WORKFLOW.md，可带
scripts 和 references；只扫描一级工作流目录，项目同 id 优先技能内置，即使项目版不合法也不
偷偷回退。旧根 workflows 不再读取。query 仅给候选，核对适用范围并显式 load 后按授权执行。

内置 topic-exploration、workflow-review、workflow-create 随技能分发；用户定制时复制到
项目同名目录，不改安装目录。list/search/load 只读，无需初始化、不创建状态。

## 定义契约

frontmatter 的 description 必填，name 为机器名，alias_name 为展示名，tags 辅助检索。
正文包含适用、步骤、判断点和完成标准；详细执行规范统一见
[技能说明](../../skills/zj-llm-wiki/references/workflows.md)。

步骤在第一个「## 步骤」章节的非空顶层列表中，每项以 tool/human/agent/verify 加冒号标注，
且标记后须有内容。至少一个工具步骤，纯人工办理流程通常应为 process 知识页。四类步骤分别表示工具调用、
等待用户、助手判断写作、核验；加载返回分类步骤与资源，不自动运行脚本。
脚本需写用途、参数、输入输出、失败行为；执行前核对风险，联网和授权不能隐含。

## 检索与产物

list 含非法项的 `error` 和修复提示 `hint`（若有）；search 仅返回有效候选，load 拒绝非法定义。
用内置 `workflow-review` 评审旧定义：项目项按工作区相对 `main`、内置项按技能目录相对
`skill_path` 定位主文件，不能用 load 读取无效定义。经确认修复后重新 list、load、search 核验。
有效定义的 load 返回全文、元数据、分类步骤和资源；候选含 applies，用于判断是否适用。
完整字段见[CLI](cli.md)。

产物放 wiki/runs/workflows/<id>/<本次主题>/，可分 cache/output；不与定义混放，不覆盖上轮产物。
定义、话题和产物所在 wiki 整目录不作为来源摄入。普通综合问答按内置探索流程检索页面和
原文，保存话题先征得同意；话题格式见[话题说明](topics.md)。

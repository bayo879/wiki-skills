# 工作流、话题与观看区

## 路由

前缀只认消息开头，接受前导空白、全角冒号及大小写；正文中出现 wiki/workflow 不算入口。
`wiki:` 或 `workflow:` 后为空时问一句需求，不猜。

`wiki:` 下，建库走 ingest，知识综合查询加载 `topic-exploration`；用户点名工作流时直接 load。
制作演示或逐页大纲加载 `ppt_creator`，会议纪要转行动清单加载 `meeting-actions`，
评审或新建流程分别加载 `workflow-review` / `workflow-create`，但先确认该工作流存在且适用。
解析现有 PPT 是摄入，不要误路由到制作演示。要先确认资料范围再做交付物时，先用 2–4 组词检索，
列出主题簇、依据和缺口，等用户确认后续做，不重复取证。

`workflow:` 独占工作流入口：有效 id 直接 load；自然语言拆 2–4 个词 search，最多看 5 个候选。
核对 `applies`，没有符合的就答“无可用workflow”，不转知识检索，不虚构工作流。

## 加载与执行

```bash
python3 <skill>/scripts/wiki.py workflow list --json
python3 <skill>/scripts/wiki.py workflow search "关键词" --json
python3 <skill>/scripts/wiki.py workflow load "<id>" --json
```

普通 query 也带最多 5 个工作流候选，但候选不是自动指令，只有 `applies` 与需求相符才加载。
load 的 `content` 是正文，`resources` 是配套文件；按需读，不预加载整目录。
内置工作流只有技能相对的 `skill_path`，直接读 content，不按工作区拼路径。

步骤类型：`tool:` 调命令，`human:` 停下来请人做或确认，`agent:` 判断与写作，`verify:` 验证。
流程至少包含一个工具步骤；纯人工步骤应成为 process 知识页。
运行配套脚本前读用途与参数。流程依据用 WORKFLOW.md，事实依据用页面与 raw，缺依据不补编。

## 目录与所有权

`<view>` 默认为工作区 `wiki/`，由 `.wiki/wiki.json` 的 `publish.dir` 指定。
publish 仅有 dir/enabled；关闭发布只停页面推送，不取消观看区和原文目录。

| 路径 | 归属 |
| --- | --- |
| `<view>/pages/` | 引擎推送的知识页，不手写 |
| `<view>/raw/` | 提取的原文与来源链接，不手改 |
| `<view>/README.md` | 引擎重写的目录统计 |
| `<view>/workflows/<id>/WORKFLOW.md` | 项目流程，可含 scripts/ 与 references/ |
| `<view>/topics/<主题>.md` | 项目话题，一个主题一份 |
| `<view>/runs/workflows/<id>/<task>/` | 工作流产物 |

工作流和话题的优先级为观看区、旧根目录只读兜底、技能内置；同 id 观看区优先。
legacy_conflict 是版本差异警告，不改变优先级。工作流 frontmatter 的 name 为英文机器名，
alias_name 为中文展示名；修改流程不需重新摄入。
观看区、workflows、topics 整目录不作为来源扫描；变更 publish.dir 不会自动搬迁项目内容，
先移动再改配置，勿整目录删除。

页面手改不会自动收回账本，只会告警；用户明确要求收回时再运行 `sync --json`，
只收正文与证据用 `sync --body-only --json`。它只回收不推送。

## 话题沉淀

综合探索按 `topic-exploration` 的“话题文件”“沉淀前的归属判断”执行：先问用户是否保存，
已有明确授权无需重问。写 `<view>/topics/<主题>.md`，不 ingest、不建知识页、不改 `.wiki/`，
报告“未执行摄入”。按其六节结构与四类依据前缀写完，query 复核 refs/missing，修掉坏链。
稳定可执行的方法可提出工作流草稿，用户确认后再建。凭据不落盘。

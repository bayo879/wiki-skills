# 引擎数据与表结构

返回 [引擎内部](engine.md)：布局、模块职责与改动检查表在那里；修订、校验与观看区推送在
[引擎不变量：账本与页面](engine-invariants.md)，任务与并发在
[引擎任务与并发不变量](engine-task-invariants.md)。改 schema、抓取与推送链路时读这一页。

## 表

- `raws(id, name, path, parser, size, mtime, updated_at)`：`id` 是正文 sha256，一份正文一行
- `sources(key, path, digest, size, mtime, raw_digest, raw_size, raw_mtime, raw, parser,
  status, updated_at, raw_id, last_parsed_digest)`
- `links(src, dst)`
- `tasks(id, kind, subject, state, epoch, inputs, payload, last_error, attempts,
  lease_until, created_at, closed_at)`
- `task_sources(task_id, source_key)`
- `page_revs(page, rev, meta, body, digest, render_digest, view_digest, view_path, origin,
  accepted_at)`

表结构每版固定，不写迁移：`ledger.ensure_columns` 遇到有数据的旧结构直接 `E_STATE` 拒绝；
旧表全空时按当前 `SCHEMA_SQL` 重建那几张表（没有内容可保，不算迁移）。

## 数据方向（源文件到观看区）

```text
源文件 → scan_files → extract_text → <view>/raw/<key>-<digest>.md（含原文来源段）+ sources 行
                                        ↓ enqueue ingest 批任务（默认）
ingest 任务 → 读 pages/*.md 与 skips.json → 校验 → page_revs + links → 推送 → <view>/pages 副本

--legacy：↓ enqueue route 任务
route 载荷 → 校验 → 页面任务（new/merge）或来源结算（skip）
page 载荷 / page link / page import / page link --repair → 校验 → page_revs + links

<view>/workflows/<id>/WORKFLOW.md ──query/scan──→ 工作流命中（只读，不落盘）
                                        └─workflow load→ 全文 + 分类型步骤 + resources
<root>/workflows/<id>/WORKFLOW.md ──legacy 兜底──┘

<view>/topics/*.md ──query/scan──→ topics 命中（只读，不落盘）
<root>/topics/*.md ──legacy 兜底──┘
```

`raw` 文件名取来源 basename，同名按 `-2`、`-3` 顺延，不跟正文摘要走；`sources.raw` 存相对
路径。一份正文一行 `raws`：手改按整份正文采纳，挂载它的 `sources` 一起换到新摘要，文件留在
原路径。raw 末尾的 `## 原文来源` 段是渲染层生成的导航，不是原文：`split_provenance` 在
`body_digest`/`raw_body_digest` 前剥掉它，所以补链接、换挂载路径都不会让引用页 stale；
`ingest` 末尾的 `refresh_raw_provenance` 只给缺段的旧 raw 补一次，已有段的文件不重排。

`links` 是 `page_revs.meta` 里的页面 id 数组，并镜像到 `links` 表；`write_rev` 按 meta 重建，
不再从 body 的 `[[...]]` 或 `## 关联` 段解析。观看区由 `links_for` 取出链与入链，渲染成一个
`## 关联` 段，每行是 `[目标页标题](相对路径)`（账本只存 id，标题和路径由 `render_page`
的 `page_of`/`view_path` 现算）；正文里的该段在提交与推送时剥掉。`page link` 与
`page import` 的 `links` 走同一套 `check_links`/`write_rev`；`page link` 成功后立即
`sync_view`，不等下一个命令。

`page link --repair` 是唯一的推断式补链：把 `meta.sources` 经 `sources.raw` 归并到同一条
原始正文，同组页两两配对，
已有任一方向就跳过，每对只加小 id → 大 id 一条；`--dry-run` 不写修订。它只补缺边，不改变
已有方向，也不把正文 `[[...]]` 变成第二套边。

`sync` 回收观看区时先剥掉关系段，再解析末尾证据段：关系段渲染在证据之后，若先解析证据，
带关联的页面会把证据块当正文收进来、下次推送再追加一份。重复的证据段也会在回收时一并
剥掉，只保留最后一份。证据行兼容旧式 ``- `source`：quote`` 和新式
``- [`raw`](target)（`source`）：quote``；后者从括号里的 code span 取 source key，链接本身
不参与账本。

观看区 `pages/` 是账本的唯一页面落盘副本（按标题命名，`view_digest` 记录上次推送的
字节）；手改过的副本不覆盖，`sync` 收成新修订后才恢复推送。`sync` 只认
`<view>/pages/**/*.md`。

`next` 只输出 `{id, brief, template, work}`；`epoch`、`lease_until`、`attempts` 留在账本里。
`submit` 的 `--epoch` 只是兼容旧脚本的可选项，正常路径不要求。任务包由 `tasks.py` 生成，
改任务设计时只改这一处，不要在 `SKILL.md` 里补流程说明。

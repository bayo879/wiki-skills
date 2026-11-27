# 引擎不变量：账本与页面

返回 [引擎内部](engine.md)。权益记录、修订、校验与观看区推送的存储约定，编号在
`engine.md` 与其他文档里被直接引用，增删条目时同步引用处。任务、边界与并发的不变量
（11–18 条）在 [引擎任务与并发不变量](engine-task-invariants.md)。

## 不变量
## 不变量

1. **账本是唯一事实源。** 页面读取一律走 `latest_rev_row`；`page_record` 返回
   `{id, rev, meta, body, status}`。
2. **`computed_status` 每次重算。** `meta.source_digests` 与当前 `sources.digest` 不一致，
   或来源 `missing/unsupported/oversize`，页面即 `stale`；不把 status 存成可漂移的字段。
3. **修订只增不改。** `write_rev` 取 `MAX(rev)+1`，写 `digest`（元数据+正文的规范化哈希）
   与 `render_digest`（渲染文本哈希），再重建链接；页面文件只由观看区推送写出。关系边
   同样只增不删，`page link`、`page import` 与提交共用这条存储不变量。退休页面也走这条路：
   `delete_page` 写一条 `origin='delete'` 的墓碑修订（正文空、链接清空、`view_digest`/
   `view_path` 归零），`page_record` 对墓碑返回 `None`，`all_pages`、`page_ids` 与检索都
   跳过墓碑；修订号照常往后走，所以 `page restore` 或来源回来后重建同一个 id 都是新修订，
   历史一行不丢。
4. **账本不写页面副本。** `.wiki/` 只放账本、任务目录与草稿（原文在 `<view>/raw/`）；页面正文的唯一
   落盘副本在 `<view>/pages/`，由 `sync_view` 按账本推送，`render_digest` 只是渲染文本的
   历史哈希，不再用于比对文件。
5. **任务 epoch 单调。** `claim_tasks` 先回收过期 lease，领取时 `epoch = epoch + 1`；
   不重发仍在租约里的任务：有 `leased` 行时 `next` 先 `sweep_leases` 收掉过期租约，再把租约
   按 `owner` 分成自己的和别人的——自己的一律报 `E_TASK_UNSUBMITTED`（先 `submit` 或
   `release`），别人的报 `E_INGEST_BUSY` 并指出占用会话，让后来者立刻停手而不是重试等待；
   `ingest` 在入队前也过同一道检查（`--dry-run` 用临时库，不受限），避免两个执行体一起改
   任务目录与 `.wiki/tmp`；也避免「反复 next 续租」把 `attempts`、`epoch` 变成无效计数；
   `close_task` 用
   `WHERE id=? AND epoch=? AND state='leased'` 的 CAS，rowcount=0 抛
   `E_TASK_STALE`。不要用先查后写替代 CAS。漂移任务不发出，`expire_task` 置终态
   `expired` 并写 `last_error`、`closed_at`；任务行只增不删，供审计。终态不可逆：`release`
   只把 `leased` 放回队列（`UPDATE ... WHERE id=? AND state='leased'`），已关闭任务报
   `E_TASK_STALE`——把 `accepted` 任务重新发出去，等于要求再写一次已经写好的页面，之后每次
   提交都撞 `E_PAGE_CONFLICT`，这一页和它所在的任务树就再也走不动了。领取时发现 `create`
   任务的页面已经存在，`_repair_page_mode` 就地改成基于当前 rev 的 `update`：`write_rev` 与
   `close_task` 是两个事务，中间崩溃留下的正是这种任务。提交内容与账本最新修订的
   `digest` 逐字相同时按重放收尾（只关任务，不追加修订），`digest` 的算法与 `write_rev`
   共用 `_prepared`，两边不能各自演化。`enqueue_task` 做树
   唯一性：一份正文不能同时属于两棵未关闭的 page 任务树，冲突抛 `E_TASK_CONFLICT`；
   route 任务只是临时持有者，不挡新树；ingest 批任务独立成树，不参与页面父子关系。
   同一次 route 提交拆出的 page 任务共享
   `route_task`，允许同一来源按主题进入多页，是这条不变量的唯一例外。
   领取顺序按任务树深度优先：`_task_order` 以 `inputs.route_task` 判是否属于某棵树，
   页面任务（有 parent）排在来源任务之前，同层按 `created_at`、`rowid`；`rowid` 让同秒入队的
   兄弟页保持 route 里的书写顺序，链接不再靠运气。`_claim_queued` 在未指定 `--kind` 时，只要
   还有未关闭的 page 任务，就先不发新的 route 任务——一棵树没写完不换正文。
   `claim_tasks` 先用 `_active_page_tree` 钉住最老那棵未关闭的页面树，`--batch` 只在这棵树里
   发：`_batch_rows` 过滤成同一棵树，树里凑不满一批就少发，不拿别的树补位；`--kind route`
   不钉树，route 任务各自成树。树里连漂移都没有可发的任务时才退回常规顺序，避免一棵坏树
   饿死整条队列。
6. **任务快照有 9 个来源指纹。** 入队时快照 `key`、`raw_id`、`source_size`、
   `source_mtime`、`source_digest`、`raw`、`raw_size`、`raw_mtime`、`raw_digest`；
   `task_drift` 先比 stat，不一致再读字节比 digest（只是 touch 不算漂移），raw 副本则读文件、
   剥前言后按正文比 `raw_digest`——前言里的挂载路径列表变了不算漂移。报错分别为
   `source <key> changed`、`raw copy <raw> was edited`。缺指纹的旧快照直接判漂移；update
   任务还比 `base_rev`。`claim_tasks` 不发出漂移任务，直接过期；提交已过期任务返回
   `E_SOURCE_DRIFT`。
7. **校验先于写入。** `submit_route` 先整体构建 plan 再逐条应用；`submit_page` 先
   `validate_page_payload`（字段、长度、slug、链接存在性、引文逐字命中）再 `write_rev`。
   任何一步失败都不得留下部分写入。
8. **引文比较忽略空白。** 两侧都做 `re.sub(r"\s+", "", ...)`，其余逐字。
9. **观看区只在命令入口推送，一遍推送只读一次账本。** `open_wiki()` 按 `publish.enabled`
   调用 `sync_view()` 推送 `<view>/pages` 并重写 `README.md`；`workflows/`、`topics/`、
   `runs/` 不由推送维护。`sync` 用 `open_wiki(push=False)`，先读磁盘再改账本，避免推送把
   刚挪走的文件重建出第二份。`--dry-run` 不建库、不推送。推送以 `view_snapshot()` 为唯一
   输入：页面记录、发布路径、关联链接目标各算一次，逐页渲染只读快照，成本随页数线性
   （守卫：`checks_views.push_cost_checks`）。发布路径规则只在
   `view_naming.view_targets()`；同名同类型的页都加 id 后缀。
10. **没有旧页面接管。** `page_revs` 为空时也不扫描 `.wiki/pages/`：该目录不再被读取，
   账本里没有的页面不会被文件内容凭空生成；升级后残留的 `.wiki/pages/` 由用户手动删除。

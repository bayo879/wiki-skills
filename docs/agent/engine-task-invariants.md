# 引擎任务与并发不变量

返回 [引擎不变量：账本与页面](engine-invariants.md) 与 [引擎内部](engine.md)。这里承接整份
清单的 11–18 条：工作区边界、只读输入、route 检索、任务目录、单页单任务与写命令锁。编号
沿用整份清单，1–10 条在另一页。

## 不变量
11. **工作区边界。** `open_wiki` 以 cwd 为 workspace，`--root` 必须是 workspace 或其子目录；
    `--payload`、`body_file`、`page import --from`、`export` 统一走
    `inside_root`。`--dry-run` 临时库在 `<root>/.wiki/tmp/`，进程退出时删除。`ingest` 跳过
    解析后落在扫描根外的符号链接。导入 `errors.py` / `workspace.py` 前设
    `sys.dont_write_bytecode`，避免全局技能目录在区外留下 `__pycache__`。
12. **工作流只读、不进账本、查询只返回候选。** `scan_files` 在扫描根一级跳过观看区目录名和
    旧根 `workflows/`（`workflows.WORKFLOW_DIRS`），不因旧 `scan.ignore` 是否包含它而改变；
    `workflows.py` 不打开数据库、不写 `.wiki/`、不排任务。`workflow_roots(root, view_root)`
    返回观看区与旧根中实际存在的 `workflows/`，观看区在前；`scan` 按观看区、旧根、内置的顺序
    收一级子目录，同 id 只留先出现的，主文件固定为 `WORKFLOW.md`。旧根条目 `origin="legacy"`；
    同 id 两边 `WORKFLOW.md` 不同时带 `legacy_conflict`/`legacy_path`，不改变加载优先级。
    `query` 会读工作流文件，在页面、话题之外带回最多 5 个候选（`workflows`，每条带
    `applies`），但不自动加载；`workflow:` 前缀只走工作流。`workflow search` 与 query 共用
    `match()`，项目工作流与内置工作流一起参与，只返回 `valid` 项。`workflow list` 仍列出非法项并带
    `error`，`roots` 只列实际扫描到的目录（观看区在前，旧根兜底），并汇总带 warning 的项数。
    `workflow load` 的 id 必须是该目录的一级目录名或内置工作流 id，拒绝 `.`、`..`、路径分隔符
    和区外符号链接。工作流文件是活文件，不做缓存或 digest。
    步骤契约在 `workflow_steps.py` 的 `parse_steps` / `_contract`：只取第一个 `## 步骤` 到下一个二级标题之间的顶层
    列表项（缩进最浅一层），代码块、缩进子项和其他节不算；`tool:`/`human:`/`agent:`/`verify:`
    接受全角冒号与大小写变体，输出统一小写。部分步骤未标给 `W_STEP_UNTYPED`、标记后无内容给
    `W_STEP_EMPTY`；整份零标记、无 `## 步骤` 或该节无列表项在 `UNTYPED_ALLOWED` 为真
    （0.5.0）时只给 warning，翻转后（0.6.0）改判 error。有标记但没有 `tool:` 一律 invalid，
    hint 指向 `process` 页（纯人工流程不属于工作流）。
13. **话题只读且不进账本。** `scan_files` 同时跳过观看区与旧根 `topics/`，话题不会被当成
    来源。`topics.py` 先读 `<view>/topics/*.md`，再读旧根 `topics/`，按文件名去重；取
    frontmatter 的 `name/description/status/updated`，条目带 `origin`（`view`/`legacy`）；
    正文为空或文件超过 200000 字符记为非法，但不进 `query` 的 `topics`。`query` 的
    `topic_matches` 与页面 `matches` 分开计数；命中页面时 `query` 反向给 `citing_topics`；
    话题文件由 agent 直接写，不经账本。
    `parse_refs` 是纯函数，只认 `## 依据` 节的 `- ` 列表项；校验在 `cli/query.py` 的
    `resolve_topic_refs` 里做，`topics.py` 不依赖账本。
14. **观看区目录由 `publish` 配置决定。** `publish_dir_name` 要求 `dir` 是单个目录名，拒绝
    `.wiki`、`topics`、`workflows`；`ensure()` 在开关判断之前调用它，非法值即使
    `enabled:false` 也报 `E_CONFIG`。`ensure_publish` 始终创建 `<view>/`、`<view>/raw/`、
    `<view>/workflows/`、`<view>/topics/`；`enabled:false` 只跳过 `sync_view`。`runs/` 在第一次
    产物时由工作流创建，`pages/` 在推送时创建。`scan_files` 在扫描根无条件跳过该目录名，所以
    关了发布也不能拿它当来源；换掉名字后旧目录恢复为普通来源，定义、话题、产物不会自动搬迁。
    `sync_view` 对 `pages/` 的手改只告警不覆盖，`README.md` 每次推送重写；`workflows/`、
    `topics/`、`runs/` 不覆盖、不删除。
15. **旧版 route 任务必须登记检索。** `query --task <id> 词...` 每个词独立检索各返 5 条、按词分组，
    追加一行 `{ts,words,hits}` 到 `<task_dir>/queries.jsonl`；重复词不重复计配额，配额是
    `5 × max(1, ceil(chars/1000))`（`QUERY_BUDGET_CHARS`、`QUERY_WORDS_PER_WINDOW`）。
    `submit_route` 在载荷结构校验之后、写账本之前检查：没登记报 `E_NO_QUERY`，超配额报
    `E_QUERY_BUDGET`；两者都把任务退回队列，查询日志按任务目录保留，任务关闭时一起删掉，
    不留审计历史。`task_work` 把这些数字放进 `work.queries`，route brief 直接读它。
16. **任务目录只是素材，不是队列。** `next` 领取后把任务物化到
    `.wiki/tasks/<id>/`；发放仍只由 `next` 决定。默认 ingest 目录有 `brief.md`、`work.json`、
    `pages/`、`skips.json`，没有 `payload.json`；route/page 目录保留 `payload.json`。
    `payload.json` 只在不存在时写入，重领只刷新 `brief.md` 与 `work.json`，不覆盖 agent 已填
    的内容；未提交的租约任务不重发：本会话报 `E_TASK_UNSUBMITTED`、别的会话报
    `E_INGEST_BUSY`，都指向这个目录并说明归属，租约到期后按现有规则回队，漂移任务置
    `expired`。
    `close_task`/`expire_task` 成功后删目录，残留目录由 `next`、`ingest` 的
    `cleanup_task_dirs` 清掉。`submit` 对 ingest 读 `pages/` 与 `skips.json`；旧任务默认读
    `payload.json`，`--payload` 只是后备。
17. **同一页面同时只有一个未关闭的 page 任务。** 账本里用部分唯一索引
    `tasks_open_page ON tasks(subject) WHERE kind='page' AND state IN ('queued','leased')`
    兜底（`ledger.ensure_open_page_index` 建索引前把重复行置 `expired` 并迁移
    `task_sources`）。`enqueue_task` 撞 `IntegrityError` 时回查已有任务并复用；`submit_route`
    命中已领走的 page 任务仍报 `E_STATE`，不另开第二条。route 任务与来源自己的转换任务
    不计入这条约束。
18. **写命令按工作区排队。** 会写账本或观看区的命令（含 `query --task`）在 `main()` 里用
    `workspace.workspace_lock` 抢 `<root>/.wiki/lock`：持有者记录先写进
    `lock.<pid>.<rand>` 临时名，再用 `os.link` 原子发布，锁文件一出现就带 pid，不存在
    “存在但为空”的中间态，`link` 撞名即抢锁失败。等待 5 秒仍拿不到抛 `E_BUSY`（exit 4）；
    **判活优先、年龄兜底**：posix 用 `os.kill(pid, 0)` 判断持有者是否还在，还活着就不认
    陈旧——长 ingest、慢提交都可以超过任何年龄阈值，按时间抢锁会让两个写入者同时进来；
    只有判不了活时才退回时间阈值——非 posix 平台（`LOCK_LIVENESS_PROBE` 为假）用 30 分钟，
    读不出 pid 的锁（旧版本遗留空锁、没有硬链接的文件系统退回独占创建）先按占用处理，
    超过 10 秒宽限期才认作陈旧，锁内容因权限或 I/O 错误读不出来时按 30 分钟。交出锁时
    用 `(st_dev, st_ino)` 核对自己发布的那一个文件，中途被接管过就不删，避免删掉新持有者
    的锁。锁路径不是普通文件或陈旧锁无法
    删除时快速抛 `E_STATE`（exit 3），创建锁失败抛 `E_HEALTH`（exit 1）；判陈旧前先检查
    deadline，任何分支都不会绕过 5 秒上限。崩溃残留的 `lock.<pid>.<rand>` 由下一次加锁
    清扫（只删超过 30 分钟的）。`--dry-run` 且没有 `.wiki/` 时不加锁，避免试运行留下目录。

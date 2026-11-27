# 故障与恢复

原则：**`.wiki/wiki.db` 是账本与资产，观看区里的页面只是导出。** 旧版可以"删库重跑"，
这一版不行：页面正文、修订、证据都在账本里。备份优先，重跑其次。

按错误码逐条处置的速查表由技能自带，随技能分发：
[references/recovery.md](../../skills/zj-llm-wiki/references/recovery.md)。命令失败时错误对象里的
`doc` 就指向这份文件，`section` 是其中的小节标题。

## 零、命令自愈

打开账本的命令（`init`、`ingest`、`next`、`submit`、`query`、`status` 等）会补齐缺的目录、
缺的 `wiki.json`、缺的表，补了什么写在返回值的 `repaired`（路径数组，和 `created` 同形）。
看到 `repaired` 不是故障，不要去手工补 `.wiki/`；`check`、`doctor` 只诊断，不修东西。

不能自修的问题按错误码分开：`E_HEALTH`（运行时与安装、工作区不可写）、`E_STATE`（旧账本，
或另一进程正持有同一份账本）、`E_CONFIG`、`E_DB`、`E_PATH`。每类的判断与手动步骤只在技能
内手册里写一份：错误对象的 `doc` 是手册路径，`section` 是其中小节标题。

两条与旧版不同的规矩：旧版本写过数据的账本不做迁移，只有 `E_STATE` 一条路；观看区的 `.md`
是输出，没有反向导入索引的命令，所以删 `.wiki/` 之前先留档。

## 一、来源解析失败

`ingest` 的 `unsupported` 给出后缀与提示，`oversize` 给出限额。按顺序处理：

1. **PDF 无文本层**（扫描件）：不要建页，也不要自行安装 OCR 或下载语言包。让用户提供
   OCR 文本或可复制版本，另存为 `.md` 后再 `ingest`。
2. **PDF 有文本但乱序**：`pdftotext -layout` 已默认开启；仍乱序时直接打开观看区 `raw/` 下对应的文件
   抽查前几十行，必要时 `--force` 重跑；不要基于乱码写页。
3. **DOCX 解析为空**：确认是 `.docx` 而非改扩展名的 `.doc`；老 `.doc` 先用办公套件另存。
4. **编码问题**：文本按 UTF-8 → GB18030 → Latin-1 降级；仍异常时抽查 raw，不要凭印象补。
5. **单文件超限**：默认 50 MB。调大 `.wiki/wiki.json` 的 `ingest.max_source_bytes`，或把
   大文件移出知识库根目录。

解析失败不阻塞其他文件；`ingest` 退出码 1 只表示"有需要处理的项目"。

## 二、来源消失或内容变化

- 源文件被删除/改名：下次 `ingest` 标 `missing`，引用页变 `stale`，正文保留。回答时要说明
  "来源已不在原位"。
- 源文件恢复且摘要不变：自动回到 `done` / `stable`，不需要重写页面。
- 源文件内容改变：来源回到 `pending`，生成新的 raw，引用页变 `stale`，并重新入队 ingest
  任务。按“重读 raw → 决定 merge/new → 提交新修订”的顺序处理；旧结论失效就在正文里改掉，
  不要只在末尾追加"补充"。

## 三、提交被拒

被拒任务回到 `queued`，`last_error` 记录原因；看 `error.next`，不要原样重交。

| 错误 | 处理 |
| --- | --- |
| `E_EVIDENCE_NOT_FOUND` | 重读 raw，逐字复制引文（比较时忽略空白） |
| `E_SOURCE_DRIFT` | 来源在领取后被改；重新 `next` 取新任务 |
| `E_TASK_UNSUBMITTED` | 有领了没交的任务；按 `error.next` 先 `submit <id>`（ingest 的 `pages/`、`skips.json` 或旧任务的 `payload.json` 还在 `.wiki/tasks/<id>/`）或 `release <id>` 再 `next` |
| `E_INGEST_BUSY` | 租约在别的会话名下；立刻停止，不重试、不等待，等那个会话交完或由用户决定接手 |
| `E_TASK_FOREIGN` | 任务不是本会话领的；不要提交，交给领取它的会话 |
| `E_TASK_STALE` | 任务已关闭，或提交时租约已过期（`release` 一个已关闭任务也是它）；重新 `next`，丢弃旧载荷，按新任务重做。来源变化导致的过期是 `E_SOURCE_DRIFT` |
| `E_TASK_SCOPE` | 只提交任务 `work.sources` 里的来源 |
| `E_PAGE_CONFLICT` | 页面已被别的任务改过；重新 `next`，基于新 rev 重写 |
| `E_LINK_UNRESOLVED` | 先建链接目标页，或去掉该链接；已有页补链用 `page link` |

## 四、观看区被手改

除了 `page import` / `page link` / `page restore`，对 `<view>/pages/*.md`（默认 `wiki/pages/`）的直接
修改不算数：下一条会启动引擎的命令推送时发现副本与账本不一致，只告警、不覆盖，这一页在
观看区整体冻结（既不覆盖，也不按新标题改名）。

要保留手改内容，运行 `sync` 收成新修订（`origin=sync`）；元数据也改过的用
`page import <id> --from <文件>`，`sync --body-only` 只取正文与证据。回收之前，`page import`
改的标题不会在观看区出现新文件名。

`<view>/raw` 是原文唯一副本：手改会在下一次 `ingest` 被采纳为账本事实，而不是被还原；一份
正文被多个来源共用时整份采纳，所有来源一起换摘要，文件留在原路径。
改坏后删掉该文件再 `ingest`，会用源文件重建（源文件也没了才会丢）。源文件内容改变且比 raw
新时 `ingest` 会主动重写 raw；只改 mtime（`touch`）不会触发。`<view>/README.md` 每次推送
重写，`pages/` 按账本重建。

## 五、数据库损坏与并发

- `wiki.db` 损坏（`doctor` 报 `E_DB` 或完整性检查失败）：从备份恢复整个 `.wiki/`。
  没有备份时，页面正文只能从观看区 `<view>/pages/` 或 `export` 产物里人工抢救，且无法
  自动重建任务与修订历史——这是本版最需要避免的故障。
- 并发：SQLite 有 busy timeout，但不要并行跑两个写命令。多个 agent 同时工作时，用
  "一个写者 + 其他只读" 的约定。租约记着领取会话（`next` 的 `owner`，默认取宿主注入的
  会话 id，终端用 `--owner` 或 `$LLM_WIKI_OWNER`），别的会话来领取直接报 `E_INGEST_BUSY`、
  提交报 `E_TASK_FOREIGN`，不再让多个会话轮流取同一队列；租约只防同一任务被重复领取，
  不解决库级写冲突。
- 中断：数据库写入在事务内，观看区文件用临时文件 + 原子替换；中断后重跑同一条命令即可。
  已领取未提交的任务在 15 分钟后可被重新领取。

## 六、工作区边界

- 所有命令在工作区根目录执行；`--root` 只接受当前目录或它下面的子目录，越界返回
  `E_PATH`，不要用 `cd` 绕过。
- 资料在工作区外：请用户把那个目录作为工作区打开，或复制进来；不要跨区扫描、读写。
- 草稿、载荷、导出与临时文件都在 `.wiki/` 下；`--dry-run` 的临时库在 `.wiki/tmp/`，
  退出时清理。

## 七、备份与迁移

```bash
# 最小备份：账本 + 配置（不含原文与观看区）
tar czf wiki-ledger-$(date +%F).tgz .wiki/wiki.db .wiki/wiki.json

# 完整备份：账本 + 观看区（原文、页面、话题、工作流定义与产物都在这里）
tar czf wiki-full-$(date +%F).tgz .wiki wiki

# 只导出可读页面（不含账本，用于浏览或迁移参考）
python3 <技能>/scripts/wiki.py export ./wiki-export
```

`wiki` 是默认的观看区目录；改了 `publish.dir` 就换成那个名字。原文只在 `<view>/raw/`，
不在 `.wiki/`：只备份 `.wiki/` 会丢掉全部原文副本（以及你在 raw 里改过、已被账本采纳的
文本），还原后引用这些原文的页面会全部 stale。

整个根目录搬迁时连 `.wiki/` 与观看区一起复制；`sources.key` 是相对路径，根目录移动不影响
引用。只复制技能目录不会带走知识库。

## 八、什么情况下停下来问人

- 两份来源对同一事实给出互斥口径，且都像正式文件。
- 来源涉及个人隐私、合同金额、未公开人事信息，而用户没有说明可否入库。
- 需要 OCR、解密或访问知识库之外的系统。
- 页面大量 `stale` 且无法判断应以哪版为准。
- 需要整批重建账本（单页没有删除命令；来源全没了的孤儿页由 `ingest` 退休，历史仍可取回）。

停下来时说明：哪一页、哪两个来源、冲突点、可选处理方式。不要自行选一个继续。

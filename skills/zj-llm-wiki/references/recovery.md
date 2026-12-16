# 故障恢复

先看命令的 error.code/message/next 与 data。退出码 0 为命令成功、1 为内容/配置/读写错误、
2 为参数/路径错误；status 成功仍需检查 complete。页面与 raw 是实际资产，清单不是正文数据库。
不要自动删目录、丢弃用户手改、迁移旧库或初始化 Git。

## 运行时与边界

要求 Python 3.12+；技能不安装 Python、不改 PATH。`E_PATH` 表示路径越出工作区或根不是目录，
请用户选择正确工作区或把资料复制进来，不用跨区路径绕过。`E_IO` 时检查权限、编码和磁盘空间。
query/status/check/workflow 不创建状态，空库无需 init；没有 init 命令。

## 解析与依赖

failed/unsupported/oversize/truncated/vanished 都需要报告，不能因其他文件成功就宣称完整。

- 扫描件、无文本层：请用户提供外部 OCR 后的可搜索版本；不要自装 OCR。
- 损坏、加密或旧格式：修复、解锁或另存现代格式；不要从乱码编造结论。
- 缺依赖：检查 dependencies 事件、网络、包源和已有包管理器。Python 包装在 `.wiki/deps/python/`，
  不自行 sudo；系统 LibreOffice 安装可能需要用户授权。不允许安装时设置清单
  config.ingest.auto_install_dependencies=false，具体边界见[解析说明](parsing.md)。
- 超大文件：拆分或在备份清单后调整 config.ingest.max_source_bytes。正文截断仍需拆分，不以调大文件限制掩盖。

修好后运行 `ingest --only "来源路径" --json`，再检查受影响页面。dry-run 不解析，不能用它证明可读性。

## 来源缺失或变化

ingest 标 missing/failed 时保留旧 raw 和页，status 报异常。优先恢复原路径来源再 ingest；
来源改名被视为旧 key 缺失和新 key 新增，不自动迁移引用。没有自动撤回/重定位命令，先向用户
说明影响，再决定人工处理；不自行删清单条目、raw 或知识页来消除异常。
旧 raw 保留是有意设计：它是旧 key 的原文证据，删掉会让仍引用它的页面失去依据；清理由用户决定。

用 `--only` 局部摄入时，范围外的来源本批没扫到，不会进 `vanished`；若它们已从磁盘消失，
会列在 `unscanned_missing` 里，清单状态不变，同时写进清单的 `unscanned_missing` 字段，
所以事后 `status` 一条命令也能看见（带 `W_UNSCANNED_MISSING` 警告）。看到这个字段不要当成本批范围的删除，
要处理就显式扫它的父目录；文件恢复后下一次 ingest 会自动把它从字段里去掉。
`unscanned_missing` 不参与 `status.complete` 判定——没扫过的范围不构成缺失证据。

来源内容变化后重读新 raw，直接修正已有主题页、更新 sources.raw_digest 和引文，再 check/status。
过期 skip 要以新 raw 重新判断。不能只替换指纹而不核对结论。
raw 被手改/损坏时不会作为新事实采纳；源文件仍在可重新 ingest 恢复。知识页手改直接生效，
不需要 sync；更新前先读旧页，保留仍有效内容。

## 页面检查失败

按 check 的 path/code/message 修复实际文件：E_META 元数据、E_ID 重复身份、E_SECTION 缺章节、
E_LINK 目标 id 不存在、E_SOURCE 未声明/未知来源、E_RAW 原文路径或指纹异常、E_QUOTE 引文不匹配。
W_STALE 是来源变化/不可用警告，结合 status.stale_pages 处理。检查只读，不回滚、不代写页面。

格式见[整理标准](curation.md)。没有 submit/release/next，也没有“提交失败退队列”。

## 清单与旧库

E_CONFIG：先备份 manifest，再修复合法 JSON、schema 和字段；保留 sources/dispositions。
不能删清单让空状态掩盖资产，不承诺从 raw 自动恢复来源历史与 skip。
E_STATE 检测到旧 `.wiki/wiki.db` 时拒绝继续，不做迁移；先备份旧库与页面，与用户确认新工作区建库，
不执行旧“删数据库再排任务”的方案。

## 备份与中断

备份原始资料、整个 wiki/ 与 .wiki/manifest.json；依赖可重新安装。Git 可由用户自行选择，技能不自动提交。
清单和 raw 单文件原子替换，但不是跨文件事务；中断后先检查资产，再重跑 ingest/check/status。
遵守单写者约定，没有锁、租约或并发恢复协议。

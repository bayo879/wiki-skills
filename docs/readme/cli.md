# CLI 契约

要求 Python 3.12+。在资料工作区执行 `python3 <skill>/scripts/wiki.py <command>`。
各命令接受 `--json` 与 `--root`；workflow 的公共参数放在 list/search/load 后。
`--root` 只能是当前目录或子目录，解析符号链接后也不能越界。

## 输出与退出码

成功与失败使用相同信封，始终有 `ok`、`command`、`data`、`error`：

```json
{"ok":true,"command":"check","data":{"errors":[],"warnings":[],"counts":{"pages":0,"sources":0}},"error":null}
```

命令失败的 `error` 包含 `code`、`message`、`next`。内容异常可能保留 `data` 供定位；参数或
配置错误的 `data` 为 null。不带 `--json` 时也是同一结构的缩进 JSON，不是另一套文本契约。
退出码：0 命令成功，1 内容/配置/读写错误，2 参数或路径错误；中断为 130。
`status` 成功不等于知识库完整，必须看 `data.complete`。

## ingest

```bash
python3 <skill>/scripts/wiki.py ingest --only "资料目录" --only "说明.txt" --json
python3 <skill>/scripts/wiki.py ingest --dry-run --json
```

- 无 `--only` 时扫描工作区；可重复 `--only` 指定文件或子树。跳过隐藏路径及整个 `wiki/`，不遍历目录符号链接。
- `--force` 重解析；平常对比内容指纹并核对 raw，未变来源免重解析。mtime 不是内容判据。
- `--dry-run` 仅返回 `would_scan`，不解析、不安装依赖、不写状态。
- 返回数组：`ingested`、`unchanged`、`failed`、`unsupported`、`oversize`、`vanished`、`unscanned_missing`、`truncated`、`dependencies`。
  前八项为来源 key，依赖项为检测/安装事件。有异常时退出 1；同批其他文件继续处理。
- `vanished` 只装本批扫描范围内已确认消失的来源，同时把清单状态改为 missing。
  `unscanned_missing` 装本批没扫到、但文件系统上已不存在的来源，只按存在性判定，
  不解析、不读内容，也不改清单状态。三者合起来能区分「本批确认存在 / 本批确认消失 / 本批未扫但已消失」。
  每次 ingest 整体覆盖这个清单，文件恢复后自动消失。
- 来源 key 是工作区相对路径；raw 路径由 key 的 SHA256 稳定生成，内容变更不改名。
- 来源缺失/失败保留旧 raw 与页面；截断独立报告，不能声明全文完整。

## context

```bash
python3 <skill>/scripts/wiki.py context
```

摄入后用一次只读调用准备整理导航，不返回原文或页面正文，也不写入状态。`data` 包含：

- `status`：与 `status` 命令的 `data` 相同。`ok=true` 只说明导航准备成功，不代表 `status.complete=true` 或语义完整。
- `sources`：按 key 排序，包含待整理来源、异常来源以及被页面引用的未知、非 ready 或指纹不匹配的来源。未变的共同来源不会仅因同页过期被额外加入；但如果该页是它唯一的覆盖且没有有效 skip，`status` 会将它列为待整理，`context` 也会保留。每项为 `key`、`raw`、`raw_digest`、`status`、`error`、`referenced_pages`。异常时 raw 路径和指纹可能指向旧资产或不可读文件；未登记来源的 `raw`、`raw_digest`、`status` 为 null。
- `referenced_pages` 是各来源条目的字段，按来源 key 匹配（不要求指纹相同），以 `{id, path}` 列出已知引用页。它是必须核对的范围，不是影响范围上限；当前 skip 不隐藏过期引用。
- `pages`：按路径排序的可读页面目录，每项为 `id`、`title`、`summary`、`boundaries`、`path`；缺字段为 null，重复 id 仍按路径分别列出。
- `diagnostics`：页面读取错误；元数据和证据等问题见 `status.checks`。

## query

```bash
python3 <skill>/scripts/wiki.py query "批准" "负责人" --limit 5 --json
python3 <skill>/scripts/wiki.py query --page approval --json
```

返回 `pages`、`raw`、`topics`、`workflows`、`diagnostics`。直接扫描当前文件，不依赖预建索引；
每项携带实际路径，页面带状态，`--page` 返回该稳定 id 对应的正文和元数据。raw 独立列出，
不能冒充已整理知识页。无命中是正常结果；坏页诊断不隐藏其他可读内容。
工作流只是候选，不自动加载或执行。话题与工作流详见对应产品文档。

## check 与 status

`check` 只读验证页面 id 唯一、元数据、类型章节、links 目标、raw 路径及逐字引文。
`## 依据` 里只有 `- [key](path)：引文` 开头的项算证据，其后的缩进续行并入同一条引文，
用于逐字引用跨行原文；其他行（说明段落、分隔线、小标题）忽略，不报错。
引文比较忽略空白和 Markdown 结构符（`-`、`#`、`>`、`|`）。
返回 `errors`、`warnings`、`counts`；每条诊断有 `path`、`code`、`message`。错误退出 1，
过期来源为 warning，需再看 status。检查不会阻止用户保存文件，也不会修正或覆盖文件。

`status` 即时计算 `pending_sources`、`stale_pages`、`skipped`、`anomalies`、`unscanned_missing`、
`complete`、`pages`、`covered`、`warnings`、`checks`。
有效页面中的当前来源引用或有效 skip 可覆盖来源；异常、无覆盖来源、过期页或检查错误均阻止 complete。

`unscanned_missing` 列出清单记录的「未扫但已从磁盘消失」来源，与已确认缺失的 `anomalies` 分开；
非空时给出 `W_UNSCANNED_MISSING` 警告。它不参与 `complete` 判定——没扫过的范围不构成缺失证据。

`complete` 只是机械事实：没有待整理来源、过期页、来源异常和检查错误。它**不证明形成了知识**——
全部来源都被 skip 时 `complete=true` 且 `pages=0`。因此读状态必须同时看以下三项：

- `pages`：可读知识页数量；`covered`：被有效页面引用的当前来源 key。
- `warnings[].code`：`W_NO_PAGES` 表示没有任何页面；`W_NO_COVERED_SOURCE` 表示有页面但没有页面引用当前来源。
- 出现上述 warning 时，不得把 `complete=true` 报告为“资料已整理完成”，须说明未形成知识或补齐页面。

机械覆盖不是语义覆盖证明，一条引文不能证明整份资料已被充分整理。

## skip

```bash
python3 <skill>/scripts/wiki.py skip "资料.txt" --raw-digest "当前raw正文指纹" --reason "与已有页重复，无新增事实" --json
```

只记录当前 raw 指纹和非空理由，不创建任务。来源变化后旧 skip 自动失效；不能跳过解析失败或
不存在的 raw 来掩盖异常。指纹从清单/当前来源信息读取，不猜值、不用源文件二进制摘要代替。

## workflow 与 version

```bash
python3 <skill>/scripts/wiki.py workflow list --json
python3 <skill>/scripts/wiki.py workflow search "关键词" --limit 5 --json
python3 <skill>/scripts/wiki.py workflow load topic-exploration --json
python3 <skill>/scripts/wiki.py version --json
```

项目定义只从 `wiki/workflows/` 读取，同 id 覆盖技能内置；旧根目录不再兜底。
load 给出正文、分类步骤和资源清单，执行前核对适用范围并读取脚本。

## 状态与配置

`.wiki/manifest.json` 的 schema_version 为 1，包含 `config.ingest`、`sources`、`dispositions`。
来源状态为 ready/failed/unsupported/oversize/missing，另有 error 说明（含 truncated）。
`config.ingest.max_source_bytes` 默认 50,000,000，0 为不限源文件大小；
`config.ingest.auto_install_dependencies` 默认 true。提取正文仍有 4,000,000 字符上限。
配置先备份再修改，保持清单中已有来源与 skip，不把清单当页面存储。

普通 query/status/context/check/workflow/version 均只读，空工作区也不创建 `.wiki/`。
ingest 与 skip 写清单，单写者协作；不提供锁、队列、租约、修订数据库或自动 Git。
旧库检测到 `.wiki/wiki.db` 会拒绝，不做迁移；不要以删除数据库作为未经确认的恢复步骤。
错误恢复见[技能恢复手册](../../skills/zj-llm-wiki/references/recovery.md)。

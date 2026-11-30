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
- 返回数组：`ingested`、`unchanged`、`failed`、`unsupported`、`oversize`、`vanished`、`truncated`、`dependencies`。
  前七项为来源 key，依赖项为检测/安装事件。有异常时退出 1；同批其他文件继续处理。
- 来源 key 是工作区相对路径；raw 路径由 key 的 SHA256 稳定生成，内容变更不改名。
- 来源缺失/失败保留旧 raw 与页面；截断独立报告，不能声明全文完整。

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
返回 `errors`、`warnings`、`counts`；每条诊断有 `path`、`code`、`message`。错误退出 1，
过期来源为 warning，需再看 status。检查不会阻止用户保存文件，也不会修正或覆盖文件。

`status` 即时计算 `pending_sources`、`stale_pages`、`skipped`、`anomalies`、`complete`、`checks`。
有效页面中的当前来源引用或有效 skip 可覆盖来源；异常、无覆盖来源、过期页或检查错误均阻止 complete。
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

普通 query/status/check/workflow/version 均只读，空工作区也不创建 `.wiki/`。
ingest 与 skip 写清单，单写者协作；不提供锁、队列、租约、修订数据库或自动 Git。
旧库检测到 `.wiki/wiki.db` 会拒绝，不做迁移；不要以删除数据库作为未经确认的恢复步骤。
错误恢复见[技能恢复手册](../../skills/zj-doc-wiki/references/recovery.md)。

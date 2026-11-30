---
name: wiki-test02
metadata:
  name_cn: 浙江-文档智库
description: "将工作区内的 PPT/PPTX、PDF、DOC/DOCX、Excel 和文本资料整理成可检索、可追溯的 Markdown 知识库。用于建库、增量摄入、知识问答和执行已有工作流，也响应 wiki: 或 workflow: 前缀。"
---

# 浙江-文档智库

## 用户怎么用

1. 在 TeleAgent 技能广场找到“浙江-文档智库”，添加到本地。
2. 选择存放资料的工作区，输入“初始化”，系统将开始加工 Wiki 知识。
3. 等待知识加工完成后，即可在工作区直接提问，使用知识库问答。

用户说“初始化”时，执行下方完整的摄入与任务循环，不只是运行 `init` 创建空库；
加工完成后告知用户可以直接提问。已有知识库直接检索，新增资料再做增量摄入。
也可以明确提出需求，例如：

- `wiki: 把这些 PPT、PDF 和 Word 整理成知识库`
- `wiki: 摄入刚新增的资料`
- `wiki: 梳理产品方案的差异，并给出出处`
- `workflow: <工作流名称或需求>`

首次使用说明资料范围；结束时报告成功、未支持、失败文件及待处理任务，不把“已解析”说成“已建库”。

### 使用时主动提示

首次使用、用户问“怎么用”或操作受阻时，按当前阶段给出简短提示，不要求用户掌握命令行：

- 尚未开始：“请先选择存放资料的工作区，再输入‘初始化’，我会开始整理知识库。”
- 开始加工：说明本次处理的资料范围；过程中简报已解析、待加工和异常数量，不编造百分比或预计时间。
- 全部任务完成：“知识加工已完成，可以直接提问，例如‘这些方案有什么差异？’；新增资料后告诉我‘更新知识库’即可。”
- 部分失败或仍有任务：说明哪些资料尚不可用于问答及原因，不笼统宣称完成；给出一项明确的下一步操作。
- 缺依赖：提示正在检测并自动安装所需解析器；安装受阻时说明网络或权限原因。扫描件提示先做 OCR，不让用户改账本或任务文件。

用户说“更新知识库”或“新增资料”时走增量摄入。已有库的普通提问直接检索，不要求加 `wiki:`，
也不在每次回答时重复初始化说明；内部任务与 JSON 由 agent 处理。

## 格式与速度

| 格式 | 解析方式 |
| --- | --- |
| PPTX/PPTM | 直接读取 XML，保留幻灯片顺序、文字、表格和备注，不运行宏 |
| DOCX/DOCM | 直接读取 XML，保留段落、表格、页眉页脚和脚注，不运行宏 |
| XLSX/XLSM | 直接读取 XML，按工作表保留单元格地址、文本和缓存值；不计算公式 |
| PDF | 优先 PyMuPDF，其次 pdftotext，最后 pypdf；需有文本层 |
| PPT/DOC/XLS/RTF | 复用已有转换器；缺少时 XLS/RTF 自动装轻量库，PPT/DOC 自动尝试安装 LibreOffice |
| Markdown、TXT、HTML、CSV、JSON 等 | 直接提取文本 |

现代 Office 格式无需第三方 Python 库。增量摄入跳过未变化文件；同批同格式的相同文件复用解析。
缺依赖时自动安装：Python 包装在 `.wiki/deps/python/`，不改全局 Python；LibreOffice 通过已有包管理器安装，需网络和相应权限。
默认不 OCR、不渲染、不上传资料；扫描件、图片文字及图形语义不会自动识别。安装失败给恢复提示，不声称已读全。
离线设置与格式边界见 [文档解析](references/parsing.md)。

## 建库与增量摄入

所有命令在业务工作区根目录执行；`<skill>` 替换为本技能绝对路径。需 Python 3.12+，
Windows 可用 `py -3`。不必先运行 `init` 或 `check`。

```bash
python3 <skill>/scripts/wiki.py ingest --json
python3 <skill>/scripts/wiki.py next --json
```

1. 查看 `ingest` 的 `failed`、`unsupported`、`oversize`；`queue.open > 0` 时继续取任务。
2. 每次只领一个；读返回的 `brief`、`work`、`template`，按要求填写 `.wiki/tasks/<id>/payload.json`。
3. route 任务先登记检索，再决定新建、合并或跳过；优先合并已有主题。

```bash
python3 <skill>/scripts/wiki.py query --task <id> "主题词" --json
python3 <skill>/scripts/wiki.py submit <id> --next --json
```

提交成功后直接处理 `data.next.tasks`，不要重复领取；仅 `next.complete=true` 且无发布错误时报告完成。
`count=0` 但未完成时按 `state/action/progress` 恢复，不能把空队列当成加工完成；有 error 按其指引处理。
中断或未使用 `--next` 时再运行 `next`。重复摄入直接再跑 `ingest`，不要删除 `.wiki/` 或常规使用
`--force`。只处理指定文件用 `ingest --only "资料/方案.pptx" --json`，`--only` 可重复。
开始处理任务前读 [任务规则](references/tasks.md)，写知识页时按 [整理标准](references/curation.md)。

## 检索与工作流

```bash
python3 <skill>/scripts/wiki.py query "关键词" --json
python3 <skill>/scripts/wiki.py query --page <page-id> --json
python3 <skill>/scripts/wiki.py workflow load "topic-exploration" --json
python3 <skill>/scripts/wiki.py workflow search "需求关键词" --json
python3 <skill>/scripts/wiki.py workflow load "<id>" --json
```

单点查事实直接 `query`；综合梳理加载 `topic-exploration`。回答给页面 id 与源文件 key，
数字和关键结论核对返回的 `sources[].raw`；页面与原文冲突时以原文为准，缺依据就说明。
普通查询只读，不会自动建库；尚未初始化时先摄入。

`workflow:` 只检索或执行工作流，核对候选 `applies` 后加载；无合适候选就答“无可用workflow”，
不转为知识问答。`wiki:` 按需求摄入、问答或执行点名工作流；制作 PPT 等交付物不等于摄入 PPT，
应加载匹配的工作流。前缀为空时问一句；用户要求先确认范围时，完成检索后等待确认。
工作流、话题及观看区的维护见 [工作流与产物](references/workflows.md)。

## 边界与恢复

- 只读写当前工作区，`--root` 只能指向当前目录或其子目录；区外资料请用户切换工作区或复制进来。
- 临时文件放 `.wiki/tmp/`，草稿放 `.wiki/drafts/`；根目录下的非隐藏文件可能被作为来源。
- `.wiki/` 的账本、队列和锁由引擎维护；只编辑当前任务的 `payload.json`，不改其他任务文件。
- 默认 `wiki/pages/`、`wiki/raw/` 和 `wiki/README.md` 是引擎产物，不手写；用户要求收回手改时才用 `sync`。
- 解析可复用，但摄入任务只有一个写者：不派子智能体或多个会话并行 `next/submit`。
- 提交被拒后按 `error.next` 修正，重新 `next` 领取再提交；中断后先完成自己未交的任务。
- `publish_error` 表示提交已保存但发布失败，按提示重试发布，不重复提交，也不声称产物全部就绪。
- `E_INGEST_BUSY` / `E_TASK_FOREIGN` 立即停止，不重试、不抢任务；`E_BUSY` 等写入结束，不删锁。
- 其他失败按 `error.next`，必要时读 [恢复手册](references/recovery.md)，不绕过校验或删库重来。

TeleAgent 环境下，初始化时征得用户同意后，才把“存在 `.wiki/` 的工作区优先检索 wiki”记为长期偏好。

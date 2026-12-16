# 文档解析与提速

## 依赖选择

PPTX、DOCX、XLSX 及其含宏版本直接用标准库读取 ZIP/XML，不启动 Office、不运行宏。
文字提取不等于版面还原，图片、图表与嵌入对象的内容不会自动识别。

PDF 至少需要一个文本后端，优先顺序如下：

1. **PyMuPDF**：进程内原生解析，适合大量 PDF；确认部署场景满足其许可证要求。
2. **pdftotext**：Poppler 命令行工具，保留文本布局。
3. **pypdf**：纯 Python 兜底，复杂或大型 PDF 可能较慢。

摄入时自动检测。已有后端可以使用就不安装；全部缺失时，在 `.wiki/deps/python/` 创建隔离环境，
优先安装 PyMuPDF，原生包无法安装时尝试 pypdf。环境随工作区复用，不改全局 Python、不安装 Python 本身。
解析在子进程执行，超时 45 秒。每种依赖每轮最多尝试安装一次，安装过程写 stderr，JSON 返回 `dependencies`。
Python 包从当前 pip 配置的包源下载，仅安装二进制分发包，单次安装上限 180 秒；不会上传资料。

不要为单份 PDF 默认安装一整套 OCR、渲染或模型工具链。已有后端能够读取但没有文本时，
提示用户先在外部 OCR，生成可搜索 PDF 后再摄入；加密文件先另存为解锁副本。

老版 `.ppt/.doc/.xls` 与 RTF 优先复用已有 LibreOffice；`.ppt` 可用 `catppt`，`.doc` 可用 `antiword`。
没有转换器时，`.xls` 自动安装 xlrd，RTF 自动安装 striprtf 到同一隔离环境；`.ppt/.doc` 自动尝试安装 LibreOffice。
macOS 使用已有 Homebrew，Windows 使用已有 winget；Linux 仅在当前账号已是 root 时调用已有 apt-get/dnf/apk。
不安装包管理器、不自行 sudo、不绕过系统授权；没有包管理器、网络或安装权限时，报告 `E_DEPENDENCY` 并建议另存现代格式。
LibreOffice 属于系统应用，不在 Python 隔离环境内，安装上限 600 秒。系统安装可能需要宿主授权，不能保证静默完成。
LibreOffice 用独立用户配置、无界面模式转换，临时产物只在工作区 `.wiki/tmp/` 内，
完成或失败后清理；转换超时为 45 秒，坏安装和坏文件会报告 `failed`。
旧格式冷启动明显慢于直接读取现代格式，不承诺相同速度。

离线或禁止安装时，设置 `.wiki/manifest.json` 的 `config.ingest.auto_install_dependencies` 为 `false`；
`--dry-run` 始终不安装依赖，只检测和使用已有工具。扫描件、坏文件、加密文件不会触发反复安装。

## 内容范围

- PPTX：按演示文稿实际顺序读取文字、表格与备注，不按文件名排序；纯图片幻灯片不生成虚假正文。
- DOCX：保留正文段落、换行、制表符、表格列边界，补充页眉页脚与脚注、尾注。
- XLSX：保留工作表名与单元格坐标；读取共享字符串、内联字符串、数值、布尔值和公式缓存。
  不重算公式、不把 Excel 日期序列号自动解释为日期，引用这些数值前核对源文件格式。
- PDF：只读取文本层；多栏、复杂表格、混合扫描页需抽查，局部图片中的文字可能缺失。
- HTML：去掉脚本与样式，保留块边界。其他支持的文本格式直接解码。
- 单份源文件默认上限 50 MB，提取正文最多保留 4,000,000 字符；不是全文无限制导入。

## 保持快速

常规刷新直接 `ingest`；始终核对源文件内容指纹，内容相同且 raw 完整时跳过重解析。
只更新少量文件时用可重复的 `--only`，不要无故使用 `--force`。
来源各有稳定 raw 路径，不承诺同批解析结果缓存或跨来源 raw 去重。

解析与知识编纂是两阶段：`ingest` 提取原文，agent 按[整理标准](curation.md)直接编辑页面。
遵守单写者约定，避免同时改同页。

## 看结果

`ingest --json` 返回 `ingested`、`unchanged`、`unsupported`、`failed`、`oversize`、`vanished`、
`unscanned_missing`、`truncated` 和 `dependencies`，来源数组中的值是 key；清单记录 parser、size、raw 路径和摘要。
`vanished` 只含本批扫描范围内确认消失的来源；`unscanned_missing` 含本批未扫但磁盘上已不存在的来源，
清单状态不变。
异常文件不阻断其余来源；修好后可 `ingest --only "原文件路径" --json` 重试。
重解析失败或来源缺失时保留旧 raw 和页面，status 仍报告异常，不宣称旧内容已更新。
raw 由摄入维护，手改不被采纳为事实；再次 ingest 会从源文件恢复，知识页不会被 ingest 重写。
截断会使完成条件不成立，需拆分来源再处理。`--dry-run` 只列扫描候选，不实际解析或写状态。

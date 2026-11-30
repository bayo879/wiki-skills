# 清单与页面数据

返回[引擎布局](engine.md)。没有 SQL 表或页面修订镜像。

`.wiki/manifest.json` schema_version=1，包含 config.ingest、sources、dispositions。
sources 以工作区相对来源 key 索引，记录 key、digest、size、mtime_ns、parser、raw、raw_digest、
status、error。状态 ready/failed/unsupported/oversize/missing。dispositions 记录 raw_digest 与 reason。
源文件 digest 是二进制 SHA256，raw_digest 是规范化提取正文指纹，不可混用。

raw 固定为 wiki/raw/<来源key的SHA256>.md；frontmatter 有 source、source_digest、raw_digest、parser。
来源变化在原路径更新 raw；失败或缺失保留旧副本，不删除页面。raw 手改不能替代来源。

知识页直接从 wiki/pages/**/*.md 读取。身份由 id 决定，元数据含 title/type/summary/boundaries/
sources/links；sources 每项 key/raw_digest，links 为页面 id。结构字段用单行 JSON。
正文包含类型章节与依据，逐条 Markdown 链接到 raw 并附逐字引文。示例见技能 templates。

数据方向是：来源 → ingest → raw＋清单 → agent 读 raw/检索旧页 → 直接编辑页面。
query/check/status 读取当前文件，不写索引或页面。工作流从 wiki/workflows 或技能内置读取，
话题从 wiki/topics 读取；均不摄入、不在清单保存正文。

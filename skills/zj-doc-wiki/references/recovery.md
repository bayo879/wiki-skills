# 恢复手册：命令跑不动时看这里

命令失败时返回的错误对象里，除了 `code`、`message`、`next`，还有两项：

- `doc`：本文件的绝对路径；
- `section`：本文件里对应的小节标题。

先按 `error.next` 处理；`next` 说得不够，就翻到 `section` 指定的那一节。只有这两项都没给
的错误（载荷校验、队列被别的会话占用这类），按 [任务规则](tasks.md)「失败」处理，不在这里。

两条通用前提：

- **不要手改 `.wiki/` 下的数据库、任务文件和锁**，也不要靠删锁抢跑。本文件给的做法都是
  命令或整目录操作。
- 要删 `.wiki/` 之前先备份（`cp -r .wiki .wiki.bak` 或整目录复制到工作区外）。账本里没有
  从观看区反向重建页面索引的路径，删了就得重新摄入、重新写页面。

## 怎么读一个失败

```bash
python3 <skill>/scripts/wiki.py ingest --json   # 失败时 stdout 仍是一段 JSON
```

退出码含义：`0` 成功（含“没有变化”“任务被跳过”），`1` 命令失败，`2` 用法或载荷不合法，
`3` 状态冲突（账本、任务、来源），`4` 工作区被占用。

`page link` 或 `page import` 报 `E_LINK_UNRESOLVED` 时，目标是还没有写进账本的页：先用
`query` 找已有页，或先完成目标页，再重试补链。空目标、指向自己报 `E_USAGE`，检查命令
参数即可，不会写修订。

自动补齐只有一种：任何打开账本的命令（`init`、`ingest`、`next`、`submit`、`query`、
`status`、`doctor` 等）在打开时，缺的目录、缺的 `wiki.json`、缺的表会当场建出来，
补了什么写在返回值的 `repaired` 里（路径列表，和 `created` 同形）。`repaired` 非空不是错误；
它说明这条命令顺手把库补全了。`check`、`workflow`、`version` 不碰账本，也不会建库。

## 运行时与安装

对应 `E_HEALTH`。`check` 的安装级检查覆盖解释器版本、技能文件是否齐全、工作区是否可写；
这条错误说明其中一项不满足，命令没有开始处理账本。

- 解释器低于 3.12：换一个 3.12 或更高的解释器跑命令。Windows 上用 `py -3` 或指向 3.12+
  `python.exe` 的完整路径；技能不下载、不安装 Python，也不改 PATH。
- 提示技能文件缺失：技能目录被部分复制或删除过，从技能市场重新安装整个技能，不要只补
  单个文件。
- 提示工作区不可写：换到工作区里一个可写目录再跑，或修权限；不要把 `--root` 指到工作区外。

不要为了让检查通过去改技能目录里的文件、改 `wiki.json` 里的路径，或跳过命令直接改账本。
检查失败时它本来就没写任何东西，修好环境重跑即可。

## 解析依赖

对应 `E_DEPENDENCY`。引擎已检测已有解析器，并按配置尝试自动安装缺失依赖。
看 `ingest.dependencies` 的 backend/status/message，安装输出不会混入 stdout JSON。

- Python 包：确认网络、pip 包源、Python venv/ensurepip 可用及工作区可写，再重新 `ingest --only "来源路径"`。
  安装环境在 `.wiki/deps/python/`；不必改全局 Python，也不要用 sudo pip。
- LibreOffice：macOS 需要已有 Homebrew，Windows 需要已有 winget，Linux 自动安装需要当前账号已具备 root 权限。
  无权限时让用户安装 LibreOffice，或将来源另存为 PPTX/DOCX/XLSX；不循环尝试安装、不自行提权。
- 离线场景：提前准备解析器，或设置 `ingest.auto_install_dependencies=false`，报告缺失依赖而不联网。
- 已能打开但无文字层：这是扫描件，先 OCR；加密或损坏文件先解锁、修复，不通过重装解析器绕过。

## 工作区不可写

对应 `E_HEALTH`，失败项是 `workspace`，`detail` 形如 `not writable: …`。

说明当前目录不能被写入（只读挂载、移动硬盘、已被清理的临时目录，或权限被改过）。换到
工作区里一个可写目录再跑，或请用户修权限。不要用 `--root` 指向工作区外来绕，那只会换成
`E_PATH`。检查失败时命令没有写入任何东西，修好重跑即可。

`.wiki` 已存在但建不了 `.wiki/lock` 时也走本节，`message` 形如
`workspace is not writable: …/.wiki/lock`；修好 `.wiki` 的权限后重跑。

## 工作区未初始化

普通 `query` / `query --page` 只读账本，不会顺手创建 `.wiki/`。找不到 `.wiki/wiki.db`
时返回 `E_STATE`，`message` 是 `workspace is not initialized`；先运行 `ingest`（或 `init`）
建立账本再查。不要把 `--root` 指向空目录来试探，那只会得到同一个错误。

## 旧账本

对应 `E_STATE`，`message` 形如 `ledger schema is older than this skill: sources, raws`。

这个技能**不做迁移**：旧版本写的账本里已有数据时，直接拒绝继续，避免把旧结构当新结构写坏。

处理：

1. 备份：`cp -r .wiki .wiki.bak`（页面内容在观看区 `wiki/pages/`，账本外的副本也留一份）。
2. 删掉账本：`rm -rf .wiki`。
3. 重新建库：在工作区跑 `ingest`；重新摄入来源、重新排任务、按任务重写页面。

旧账本里的页面不会自动回来：观看区的页面文件只是账本的输出，没有反向导入索引的命令。
页面内容还有价值时，先手工把 `.md` 拷到工作区外留档，重建后按新来源重新写。

例外：旧结构的表**全是空表**时不需要人工介入，引擎会直接按当前结构重建这几张表，不算
迁移。所以真正的空库不会走到这条错误。

另一种 `E_STATE` 不是账本问题：`message` 说某页面已有未关闭的任务、或任务已被领取，属于
并发冲突，重新 `next` 拿当前任务再提交，不要去删 `.wiki/`。

## 配置损坏

对应 `E_CONFIG`，`message` 形如 `cannot read .wiki/wiki.json: …` 或 `publish.dir … 不合法`。

`.wiki/wiki.json` 只有一段配置：`publish`（观看区目录名、是否发布页面、话题和场景）。两种
修法：

- 手工改回合法 JSON：注意它是 UTF-8、不带 BOM，`publish.dir` 只能是一个目录名（不能是
  绝对路径、`..` 或空字符串）。
- 直接删掉 `.wiki/wiki.json`，下一条命令按默认值重建（默认 `dir` 为 `wiki`，三项发布开关
  都为 `true`）。

删文件前先看一眼里面有没有自定义过的 `publish.dir`：换过观看区目录名的话，重建后默认值会
指回 `wiki/`，旧观看区里的手改内容不会自动跟过来。

## 账本损坏

对应 `E_DB`，`message` 形如 `ledger cannot be opened: file is not a database`，或
`.wiki/wiki.db` 通不过完整性检查。

这类错误说明账本文件本身坏了（磁盘错误、被别的程序写过、复制时截断），引擎不会尝试修复：

1. 停手，不要再往这个工作区写。
2. 有备份就从备份整目录恢复 `.wiki/`（只恢复 `wiki.db` 也行，但要和 `wiki.json` 一起）。
3. 没有备份就按「旧账本」的步骤：备份后删 `.wiki/`，重新 `ingest` 重建。

不要用 sqlite 工具手工改表、也不要只删 `wiki.db` 了事（`wiki.json` 里的配置和观看区状态
会和新建的库对不上）。

## 工作区边界

对应 `E_PATH`，`message` 形如 `wiki root … is outside the workspace …`、`ref escapes the
workspace root`、`publish dir … resolves outside the workspace root`。

- 命令跑在了工作区外：`cd` 回工作区根目录再执行。`--root` 只接受当前目录或它下面的子目录。
- 观看区是符号链接、指向工作区外：把 `publish.dir` 改回工作区内的真实目录，或删掉这个链接。
- `query` 的词或 `--payload` 用了 `../` 跳出工作区：换成工作区内的路径。

边界是有意划的：跨区扫描、读写、软链把数据搬出去，都不会被放行，改路径比绕边界省事。

## 工作区被占用

对应 `E_BUSY`：另一个 wiki 进程正在这个工作区写账本（`message` 里带它的 pid）。等它结束
再重试。判活是引擎做的：持有者死掉留下的锁，下一条命令会自己接管，**不要手删
`.wiki/lock`，也不需要先判断它是不是活的**。锁文件三十分钟没动同样不是删锁的理由——长
ingest 或慢提交会一直持有它。

判定顺序就是引擎在取锁时逐条执行的：读得到 pid 且进程还在 → 有效占用；读得到 pid 但进程
不在了 → 立刻接管；读不到 pid → 先给 10 秒宽限期，超过宽限期（或平台判不了活）才按时间
阈值接管。所以这里没有留给调用方的判断空间。

锁路径本身损坏时落到 `E_STATE`：`.wiki/lock` 是目录、FIFO 等非普通文件，或持有者已死但
锁因权限、只读挂载删不掉。这一类引擎不会去读、也不会去删，按 `error.next` 交给用户修文件
系统，不要 `cat`、读文本或往 FIFO 里写数据。`.wiki` 本身不可写导致建不了锁时是 `E_HEALTH`，
按「工作区不可写」处理。

## 队列被别的会话占用

对应 `E_INGEST_BUSY`（`next`、`ingest`）与 `E_TASK_FOREIGN`（`submit`、`query`）：任务记在领取它的会话
名下，现在由另一个会话持有。`message` 里带着占用的会话 id 和任务 id，`status` 的 `leases`
也能看到当前归属。

处理：

1. 停手。不要重试、不要 `sleep` 等、不要换一个 `--owner` 假装成自己。
2. 把会话 id 和任务 id 报给用户，等对方交完，或者由用户决定让你接手。
3. 确认对方已经停了（会话结束、进程不在）并由用户授权后，才 `release <任务 id>` 把它放回
   队列，再 `next`。`release` 不校验归属，但会打印原持有方，先看清放的是哪个任务；它只接受
   还在租约里的任务，已关闭的任务报 `E_TASK_STALE`，那时结果已经写进账本，重发只会互相卡住。

同一个会话里的 `E_TASK_UNSUBMITTED` 不是这个问题：那是自己领了还没交，按 [任务规则](tasks.md) 继续当前任务。

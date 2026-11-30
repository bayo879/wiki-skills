# 摄入任务规则

## 取任务与续做

`next --json` 返回 `id`、`brief`、`template`、`work`、`owner`。任务目录
`.wiki/tasks/<id>/` 包含 `brief.md`、`work.json`、`payload.json`；只填 payload 的空位，
不改字段名，不手动创建任务。`work` 给原文位置、已有页面与 `pending_pages`。

每次只取一个任务；当前正文拆出的页面做完才会发下一份正文。`submit <id> --next` 默认读取
对应 `payload.json`；`--payload` 仅用于明确指定其他工作区内路径，`-` 表示 stdin。
提交成功或任务过期后目录会清理。任务释放后重新领取会刷新 brief/work，但保留已填 payload。

`submit --next` 成功后，`data.next.tasks` 直接给已领取的下一任务，不要再运行 next。
只有 `next.complete=true` 且无发布错误才表示本轮已知资料全部加工完成，`count=0` 只表示当前没有任务可领。
`state=needs_ingest` 时重新 ingest；`partial` 时查看 `progress` 中失败、未支持或超大文件，修好再摄入；
`blocked` 时查看 `blocked[].waiting_for` 并解决链接依赖，不重复领取。`progress.stale_pages` 列出待更新页。
有 next.error 时本次提交已经成功，
只按错误指引恢复领取，不要重交已接受任务。普通 `submit` 仍可用，之后手动 next。
有 `publish_error` 表示修订已保存但观看区发布失败；按其 next 重试发布，不重复提交，
向用户说明产物尚未全部就绪。

route 的 `page_index_scope=all` 给全部页面摘要；页面任务为 `related`，仅带关联候选，
要找其他页再 query，不为每张新页加载整库。当前任务树已核对的原文可复用，
只补读缺失/变化内容；证据仍逐条校验。同一原文的多条引文只读取和归一化一次。

`E_TASK_UNSUBMITTED` 表示自己有任务未交，按错误里的路径继续。需要稳定会话身份时，
设置 `LLM_WIKI_OWNER` 或每条命令传相同的 `--owner`；不要换 owner 绕过归属。
不需要的任务才 `release <id>`，不释放别人的任务，除非用户明确授权接管。

## route 必须先检索

```bash
python3 <skill>/scripts/wiki.py query --task <id> "词1" "词2" --json
```

各词独立检索，默认每词最多 5 条页面。配额为每 1000 字 5 个词，不足 1000 字也给 5 个；
可分次登记，重复词不重复计费。`work.queries` 给 budget/used/remaining。
命中截断时换词，不把“没搜到”当成“没有相似页”。缺登记会返回 `E_NO_QUERY` 并退回队列。

同主题优先 `merge`；同批尚未写入的主题合并到 `pending_pages`，不重复 `new`。
来源没有新事实、重复或无关时 `skip` 并写清原因。

## 页面内容

- 只写 raw 支持的事实，数字、日期、文号、责任主体可追溯；推断标“据此推断”。
- `evidence[].source` 用 `work.sources` 中的来源 key，不用链接或路径；`quote` 从 raw 逐字复制，
  一两句即可。更新时保留旧来源证据，个人联系方式不写页面。
- 按 `template.body` 固定章节填写。类型按内容选：要求/概念 `concept`，组织/系统/人物 `entity`，
  可复用步骤 `process`；读对应 `templates/<type>.md`。同主题的要求和步骤不必拆成两页。
- 新页 summary 必填，1–200 字，写一句完整结论；boundaries 说明覆盖与不覆盖。
- links 关联读者下一步可能看的 2–5 页，确无相关页才空；只指向提交时已存在的页面。
  更新只增不删，不在正文写 `[[page-id]]` 或手写 `## 关联`。引擎先发被链目标，再发依赖页；
  route 出现循环引用会报 `E_LINK_CYCLE`，先去掉循环中的一条边，全部页面建好后再用 `page link` 补回。
- 同一页面只能有一个未关闭任务；冲突按 `E_STATE` 的 next 处理，不伪造第二个任务。

完整页面粒度、合并策略及自查见 [curation.md](curation.md)。

## 失败

提交校验失败会退回队列：按 `error.message` / `error.next` 修正，重新 `next` 领取再提交，
不要拿旧 id 直接提交。`E_TASK_STALE` 时重新领取，不复用旧 payload。
`E_INGEST_BUSY` / `E_TASK_FOREIGN` 立即停手并报告占用会话，不等待、不重试、不抢任务。
`E_BUSY` 等写入结束再试，不手删锁。其他失败见 [recovery.md](recovery.md)。

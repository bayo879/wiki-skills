"""Batch ingest: one task writes several page files, then submit validates them.

Runs in its own disposable workspace so the older route/page checks can keep
their fixture state.
"""

import json
import tempfile
from pathlib import Path

from support import check, run_batch


PAGE_A = """---
id: anti-fraud-restore
title: 反诈复机
type: process
summary: 停机后本人持身份证到营业厅办理复机。
links: []
evidence: [{"source": "a.md", "quote": "需要本人持身份证到营业厅办理复机。"}]
boundaries: {"covered": "复机办理方式", "not_covered": "办理时限与资费"}
---
## 结论
停机后需要本人持身份证到营业厅办理复机。

## 步骤
1. 本人携带身份证到营业厅。
2. 向工作人员申请办理复机。

## 注意事项
来源没有说明办理时限与资费。
"""

PAGE_B = """---
id: cloud-network
title: 云网
type: concept
summary: 云网是承载政企专线的网络。
links: [anti-fraud-restore]
evidence: [{"source": "b.md", "quote": "云网是承载政企专线的网络。"}]
boundaries: {"covered": "云网承载政企专线", "not_covered": "云网的具体组成与运维方式"}
---
## 结论
云网是承载政企专线的网络。

## 要点
- 云网面向政企专线。
"""


def batch_flow(ctx):
    with tempfile.TemporaryDirectory(prefix="llm-wiki-batch-") as tmp:
        root = Path(tmp)
        (root / "a.md").write_text(
            "# 复机\n\n需要本人持身份证到营业厅办理复机。\n", encoding="utf-8"
        )
        (root / "b.md").write_text(
            "# 云网\n\n云网是承载政企专线的网络。\n", encoding="utf-8"
        )
        ingested = run_batch(root, "ingest")
        check(ctx.results, "batch ingest queues one ingest task",
              ingested["data"]["queue"]["ingest"] == 1, ingested["data"])

        task = run_batch(root, "next", "--kind", "ingest", "--batch", "1")["data"]["tasks"][0]
        task_id = task["id"]
        folder = root / ".wiki" / "tasks" / task_id
        check(ctx.results, "batch task carries a description instead of a template",
              task["brief"].get("description") and "template" not in task, task["brief"])
        check(ctx.results, "batch task has pages/ and skips.json but no payload",
              (folder / "pages").is_dir() and (folder / "skips.json").exists()
              and not (folder / "payload.json").exists(), sorted(p.name for p in folder.iterdir()))
        check(ctx.results, "batch work omits the full page index",
              "page_index" not in task["work"] and task["work"]["page_count"] == 0, task["work"])

        # 先只写一页：第二份来源没被引用也没被 skip，提交必须拒绝，但租约不能丢。
        (folder / "pages" / "anti-fraud-restore.md").write_text(PAGE_A, encoding="utf-8")
        rejected = run_batch(root, "submit", task_id, expect=2)
        check(ctx.results, "an uncovered source rejects the whole batch",
              rejected["error"]["code"] == "E_PAYLOAD"
              and "neither cited by a page nor listed" in rejected["error"]["message"],
              rejected)
        check(ctx.results, "a rejected batch keeps its lease for an in-place retry",
              (folder / "pages" / "anti-fraud-restore.md").exists(), folder)

        (folder / "pages" / "cloud-network.md").write_text(PAGE_B, encoding="utf-8")
        accepted = run_batch(root, "submit", task_id)
        check(ctx.results, "batch submit writes every page in one call",
              accepted["ok"] and len(accepted["data"]["pages"]) == 2, accepted)

        # 观看区在命令打开账本时推送；先跑一次 status 让本次提交落到文件。
        run_batch(root, "status")
        page_files = sorted((root / "wiki" / "pages").rglob("*.md"))
        check(ctx.results, "batch pages land in the view",
              len(page_files) == 2, [path.name for path in page_files])

        cloud = next(path for path in page_files if path.name == "云网.md")
        cloud_text = cloud.read_text(encoding="utf-8")
        check(ctx.results, "a page only cites the sources its evidence uses",
              '- "b.md"' in cloud_text and '- "a.md"' not in cloud_text, cloud_text)

        status = run_batch(root, "status")["data"]
        check(ctx.results, "batch submit marks its sources done",
              status["sources"].get("done") == 2 and status["pages"] == 2,
              status["sources"])
        check(ctx.results, "batch submit leaves no open task",
              status["tasks"]["open"] == 0, status["tasks"])

        # skip 路径：一份无关来源只写 skips.json 也能关任务。
        (root / "c.md").write_text("# 通知\n\n这是一份无关通知。\n", encoding="utf-8")
        run_batch(root, "ingest")
        task_c = run_batch(root, "next", "--kind", "ingest", "--batch", "1")["data"]["tasks"][0]
        folder_c = root / ".wiki" / "tasks" / task_c["id"]
        (folder_c / "skips.json").write_text(
            json.dumps([{"source": "c.md", "reason": "与主题无关"}], ensure_ascii=False),
            encoding="utf-8",
        )
        skipped = run_batch(root, "submit", task_c["id"])
        check(ctx.results, "a skipped source closes the batch",
              skipped["data"]["skips"] == ["c.md"], skipped)

        status = run_batch(root, "status")["data"]
        check(ctx.results, "a skipped source is recorded as skipped",
              status["sources"].get("skipped") == 1, status["sources"])

        # 默认每 10 个来源一批。
        for index in range(12):
            (root / f"n-{index:02d}.md").write_text(
                f"# 批量 {index}\n\n第 {index} 份材料。\n", encoding="utf-8"
            )
        many = run_batch(root, "ingest")["data"]
        check(ctx.results, "ingest splits sources into batches of ten",
              many["queue"]["ingest"] == 2, many["queue"])


def duplicate_raw(ctx):
    """Two paths with the same body are one unit: citing one covers both."""
    with tempfile.TemporaryDirectory(prefix="llm-wiki-batch-dup-") as tmp:
        root = Path(tmp)
        body = "# 云网\n\n云网是承载政企专线的网络。\n"
        (root / "dup-a.md").write_text(body, encoding="utf-8")
        (root / "dup-b.md").write_text(body, encoding="utf-8")
        run_batch(root, "ingest")
        task = run_batch(root, "next", "--kind", "ingest")["data"]["tasks"][0]
        folder = root / ".wiki" / "tasks" / task["id"]
        (folder / "pages" / "dup-page.md").write_text(
            """---
id: dup-page
title: 云网
type: concept
summary: 云网是承载政企专线的网络。
links: []
evidence: [{"source": "dup-a.md", "quote": "云网是承载政企专线的网络。"}]
boundaries: {"covered": "云网承载政企专线", "not_covered": "具体组成"}
---
## 结论
云网是承载政企专线的网络。

## 要点
- 面向政企专线。
""",
            encoding="utf-8",
        )
        accepted = run_batch(root, "submit", task["id"])
        check(ctx.results, "a duplicate raw needs only one cited path",
              accepted["ok"], accepted)
        page = run_batch(root, "query", "--page", "dup-page")["data"]["page"]
        check(ctx.results, "a duplicate raw page lists every mount path",
              page["sources"] == ["dup-a.md", "dup-b.md"], page["sources"])

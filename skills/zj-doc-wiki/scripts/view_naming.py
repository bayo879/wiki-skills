"""页面在发布树里的名字：标题怎么变成文件名，同名怎么让位。

命名是观看区的事，却要被页面层（`view_relpath`）、推送（`view_snapshot`）和
`sync` 共用。规则只有这一份，别处不要再重写；本模块只做纯计算，唯一的副作用是
看某个路径在磁盘上是否已经存在。
"""

from __future__ import annotations

import json
import re

VIEW_NAME_LIMIT = 60
VIEW_NAME_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f-\x9f]')


def view_name(title, page_id):
    """Filesystem-safe page name for the published view tree."""
    text = VIEW_NAME_BAD.sub("-", str(title or ""))
    text = re.sub(r"\s+", " ", text)
    text = text.strip(" .-")
    if len(text) > VIEW_NAME_LIMIT:
        text = text[:VIEW_NAME_LIMIT].strip(" .-")
    return text or page_id


def page_names_from(records):
    """The fields naming needs, taken from a page-record snapshot."""
    return [
        {
            "id": record["id"],
            "type": str(record["meta"].get("type") or "unknown"),
            "title": record["meta"].get("title"),
            "view_path": record["view_path"] or "",
        }
        for record in records
    ]


def names_from_ledger(conn):
    """Every page's naming fields, in one query: no links, no status.

    `all_pages` resolves edges and staleness for every page (several queries
    each); naming only needs type, title, id and the recorded publish path.
    """
    rows = conn.execute(
        """
        SELECT r.page AS page, r.meta AS meta, r.view_path AS view_path
        FROM page_revs r
        WHERE r.rev = (SELECT MAX(x.rev) FROM page_revs x WHERE x.page = r.page)
        ORDER BY r.page
        """
    ).fetchall()
    return [
        {
            "id": row["page"],
            "type": str(json.loads(row["meta"]).get("type") or "unknown"),
            "title": json.loads(row["meta"]).get("title"),
            "view_path": row["view_path"] or "",
        }
        for row in rows
    ]


def view_targets(publish_dir, names):
    """Publish path per page id for one snapshot: the one naming rule.

    Two pages of the same type whose titles reduce to the same file name both
    get an id suffix; a file already sitting at the plain path that this page did
    not publish keeps its own name too. Everything is derived from the snapshot,
    so repeated calls with the same names agree.
    """
    bases = [(item, view_name(item["title"], item["id"])) for item in names]
    shared = {}
    for item, base in bases:
        key = (item["type"], base)
        shared[key] = shared.get(key, 0) + 1
    targets = {}
    for item, base in bases:
        relpath = f"pages/{item['type']}/{base}.md"
        taken = shared[(item["type"], base)] > 1 or (
            (publish_dir / relpath).exists() and item["view_path"] != relpath
        )
        targets[item["id"]] = relpath if not taken else (
            f"pages/{item['type']}/{base} ({item['id']}).md"
        )
    return targets

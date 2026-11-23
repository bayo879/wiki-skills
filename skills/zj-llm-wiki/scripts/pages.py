"""知识页的文本层：渲染、证据切分、发布失配判定与观看区渲染。"""

from __future__ import annotations

import json
import posixpath
import re
from datetime import date

from frontmatter import yaml_scalar
from util import (
    PROVENANCE_HEADING, PROVENANCE_MARKER, digest_text, norm_key, now_iso,
    split_provenance,
)
# view_name 经这一层再出口给 wiki.py（`from pages import view_name` 的旧位置）。
from view_naming import names_from_ledger, page_names_from, view_name, view_targets

EVIDENCE_HEADING = "## 证据"

RELATION_HEADING = "## 关联"

EVIDENCE_ROW = re.compile(r"^- `([^`]+)`：(.+)$")

EVIDENCE_LINK_ROW = re.compile(r"^- \[`([^`]+)`\]\(([^)\s]+)\)（`([^`]+)`）：(.+)$")

RELATION_HEADING_RE = re.compile(r"^##\s+关联\s*$")

LINK_ESCAPES = (
    ("%", "%25"), (" ", "%20"), ("(", "%28"), (")", "%29"),
    ("#", "%23"), ("?", "%3F"), ("<", "%3C"), (">", "%3E"),
)


def _link_target(target):
    """Percent-encode the bytes that would end or redirect a Markdown link."""
    for raw, encoded in LINK_ESCAPES:
        target = target.replace(raw, encoded)
    return target


def _markdown_link(label, target):
    """A code-span label that opens a standard Markdown link on any renderer."""
    label = str(label).replace("`", "'")
    return f"[`{label}`]({_link_target(str(target))})"


def _page_link(label, target):
    """A plain-label link to another page, readable outside Obsidian."""
    label = str(label).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
    return f"[{label}]({_link_target(str(target))})"


def _relative_target(from_rel, to_rel):
    """Target for a link written inside ``from_rel``, both repo-relative POSIX."""
    from_rel = from_rel.as_posix() if hasattr(from_rel, "as_posix") else str(from_rel)
    to_rel = to_rel.as_posix() if hasattr(to_rel, "as_posix") else str(to_rel)
    return posixpath.relpath(to_rel, posixpath.dirname(from_rel))


def normalize_links(links):
    """Stable page-id list for a relation edge set; order never depends on input."""
    return sorted({str(item).strip().lower() for item in (links or []) if str(item).strip()})


def split_relations(body):
    """Drop every legacy ``## 关联`` section from a body.

    Relational text is engine-owned and rendered from ``meta.links``; a body
    section left by an older revision (or copied back from the view tree) must
    never become a second source of edges.
    """
    lines = body.split("\n")
    kept = []
    skipping = False
    for line in lines:
        if RELATION_HEADING_RE.match(line):
            skipping = True
            continue
        if skipping:
            if line.startswith("## "):
                skipping = False
            else:
                continue
        kept.append(line)
    return "\n".join(kept).rstrip()


def render_page(meta, body, aliases=None, links=None, view_path=None, raw_of=None,
                page_of=None):
    """Deterministic page text: frontmatter, body, evidence, then relations.

    Relations are rendered only when ``links`` is passed (the published view);
    the ledger's internal render stays relation-free so ``meta.links`` is the
    single stored edge set. ``view_path`` (repo-relative) turns evidence into
    standard Markdown links to the raw copy and adds raw provenance links; it
    is only passed when writing the view, never for the ledger's stored body.
    ``page_of`` maps a page id to ``(title, repo-relative path)`` so relation
    rows are real Markdown links, not Obsidian-only ``[[id]]`` strings.
    """
    body = split_relations(body)
    if meta.get("type") == "raw":
        body, _ = split_provenance(body)
    lines = ["---"]
    for field in ("id", "title", "type", "summary"):
        lines.append(f"{field}: {yaml_scalar(meta[field])}")
        if field == "title" and aliases:
            lines.append(f"aliases: [{', '.join(str(alias) for alias in aliases)}]")
    lines.append("sources:")
    for source in meta["sources"]:
        lines.append(f"  - {yaml_scalar(source)}")
    lines.append(f"status: {yaml_scalar(meta['status'])}")
    lines.append(f"updated: {yaml_scalar(meta['updated'])}")
    lines.append("---")
    lines.append("")
    text = "\n".join(lines) + body.rstrip() + "\n"
    evidence = meta.get("evidence") or []
    if evidence:
        rows = ["", "## 证据", ""]
        for item in evidence:
            raw = (raw_of or {}).get(item["source"])
            if view_path and raw:
                rows.append(
                    f"- {_markdown_link(raw, _relative_target(view_path, raw))}"
                    f"（`{item['source']}`）：{item['quote']}"
                )
            else:
                rows.append(f"- `{item['source']}`：{item['quote']}")
        text += "\n".join(rows) + "\n"
    if meta.get("type") == "raw" and view_path:
        sources = sorted(set(meta.get("sources") or []))
        if sources:
            rows = ["", PROVENANCE_MARKER, "", PROVENANCE_HEADING, ""]
            rows.extend(
                f"- {_markdown_link(source, _relative_target(view_path, source))}"
                for source in sources
            )
            text += "\n".join(rows) + "\n"
    if links:
        rows = ["", RELATION_HEADING, ""]
        for link in normalize_links(links):
            target = (page_of or {}).get(link)
            if target and view_path:
                title, target_path = target
                rows.append(
                    f"- {_page_link(title, _relative_target(view_path, target_path))}"
                )
            else:
                rows.append(f"- [[{link}]]")
        text += "\n".join(rows) + "\n"
    return text


def split_evidence(body):
    """把已发布正文末尾的 `## 证据` 段切下来（R5）。

    返回 (正文, 行列表)。末尾标题之后只要有一行不是证据行，就整段留在正文里、
    返回空列表：调用方沿用账本证据并打 warning。空行忽略。

    证据行有两种写法：旧版 ``- `source`：quote``，以及渲染层写出的
    ``- [`raw/rel`](target)（`source-key`）：quote``；两者都解析，反向回收
    才不会被新的链接写法卡住。
    """
    lines = body.split("\n")
    start = None
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip() == EVIDENCE_HEADING:
            start = index
            break
    if start is None:
        return body, []
    rows = []
    for line in lines[start + 1:]:
        if not line.strip():
            continue
        match = EVIDENCE_LINK_ROW.match(line)
        if match:
            rows.append(
                {"source": match.group(3).strip(), "quote": match.group(4).strip()}
            )
            continue
        match = EVIDENCE_ROW.match(line)
        if not match:
            return body, []
        rows.append({"source": match.group(1).strip(), "quote": match.group(2).strip()})
    if not rows:
        return body, []
    return "\n".join(lines[:start]).rstrip(), rows


def meta_mismatch(file_meta, record_meta):
    """观看区手改动了哪些元数据字段；只改正文时返回空列表（R4）。

    id/status/updated/aliases 不参与比较：id 决定归位，后三者是渲染出来的，改了也无害。
    """
    changed = [
        field for field in ("title", "type", "summary")
        if str(file_meta.get(field) or "") != str(record_meta.get(field) or "")
    ]
    if set(file_meta.get("sources") or []) != set(record_meta.get("sources") or []):
        changed.append("sources")
    return changed


class PagesMixin:
    """页面记录、修订与链接索引；由 Wiki 组合，不自带初始化。"""

    def latest_rev_row(self, page_id):
        return self.conn.execute(
            "SELECT * FROM page_revs WHERE page = ? ORDER BY rev DESC LIMIT 1",
            (page_id,),
        ).fetchone()

    def page_record(self, page_id):
        row = self.latest_rev_row(page_id)
        if not row:
            return None
        return self._page_row_to_record(row)

    def _page_row_to_record(self, row):
        """One ledger row as a page record, including the published view facts."""
        meta = json.loads(row["meta"])
        # Older revisions stored edges only in the links index. Read them back
        # once so every later write migrates the page to meta.links naturally.
        meta.setdefault("links", self.links_for(row["page"])[0])
        meta["status"] = self.computed_status(meta)
        return {
            "id": row["page"],
            "rev": row["rev"],
            "meta": meta,
            "body": row["body"],
            "digest": row["digest"],
            "render_digest": row["render_digest"],
            "origin": row["origin"],
            "view_digest": row["view_digest"],
            "view_path": row["view_path"],
        }

    def all_pages(self):
        rows = self.conn.execute(
            """
            SELECT r.* FROM page_revs r
            WHERE r.rev = (SELECT MAX(x.rev) FROM page_revs x WHERE x.page = r.page)
            ORDER BY r.page
            """
        ).fetchall()
        return [self._page_row_to_record(row) for row in rows]

    def delete_page(self, page_id):
        """Remove a page that no source or relation can justify keeping."""
        record = self.page_record(page_id)
        if record is None:
            return False
        open_task = self.conn.execute(
            "SELECT 1 FROM tasks WHERE subject = ? AND state IN ('queued', 'leased')",
            (page_id,),
        ).fetchone()
        if open_task:
            return False
        if self.config["publish"]["enabled"]:
            target = self.publish_dir / self.view_relpath(record)
            try:
                target.unlink()
            except FileNotFoundError:
                pass
        with self.conn:
            self.conn.execute("DELETE FROM links WHERE src = ? OR dst = ?", (page_id, page_id))
            self.conn.execute("DELETE FROM page_revs WHERE page = ?", (page_id,))
        return True

    def unprovenanced_pages(self):
        """Pages whose cited sources are all gone or unusable (doctor L7, ingest cleanup)."""
        found = []
        for record in self.all_pages():
            keys = record["meta"].get("sources") or []
            usable = any(
                (self.source_row(key) is not None
                 and self.source_row(key)["status"] not in ("missing", "unsupported", "oversize"))
                for key in keys
            )
            if not usable:
                found.append(record)
        return found

    def removable_pages(self):
        """Unprovenanced pages with no edges; the others stay as stale tombstones."""
        return [
            record for record in self.unprovenanced_pages()
            if not any(self.links_for(record["id"]))
        ]

    def page_ids(self):
        return {
            row["page"]
            for row in self.conn.execute("SELECT DISTINCT page FROM page_revs")
        }

    def computed_status(self, meta):
        """A page is stale when any cited source changed or vanished."""
        snapshot = meta.get("source_digests") or {}
        for key in meta.get("sources") or []:
            row = self.source_row(key)
            if row is None or row["status"] in ("missing", "unsupported", "oversize"):
                return "stale"
            if snapshot.get(key) != row["raw_digest"]:
                return "stale"
        return "stable"

    def page_ref(self, record):
        """Where `query --page` points at a ledger page: the view copy, or `page:<id>`."""
        if not self.config["publish"]["enabled"]:
            return f"page:{record['id']}"
        target = self.publish_dir / self.view_relpath(record)
        return norm_key(target.relative_to(self.root))

    def view_relpath(self, record):
        """Publish path for one page record, relative to the publish dir."""
        names = names_from_ledger(self.conn)
        if not any(item["id"] == record["id"] for item in names):
            # 还没进账本的记录（预览、刚组装好的新页）也要能算出一个名字。
            names = names + page_names_from([record])
        return view_targets(self.publish_dir, names)[record["id"]]

    def view_names(self, record=None):
        """Naming-only snapshot: right paths and titles, one query.

        A push renders every page and needs records too (`view_snapshot`); a
        single page (sync recovery, import, `page link`) only needs names, and
        resolving `all_pages` per page would make loops over files quadratic
        again.
        """
        names = names_from_ledger(self.conn)
        if record is not None and not any(item["id"] == record["id"] for item in names):
            names = names + page_names_from([record])
        targets = view_targets(self.publish_dir, names)
        return {"targets": targets, "page_of": self.view_page_of(names, targets)}

    def view_page_of(self, names, targets):
        """Relation link targets: title and repo path per page, from one snapshot."""
        return {
            item["id"]: (item["title"] or item["id"], self.view_repo_path(targets[item["id"]]))
            for item in names
        }

    def view_repo_path(self, target):
        """A publish-dir-relative path as repo-relative, for link targets."""
        return norm_key(self.publish_dir.relative_to(self.root) / target)

    def view_text(self, record, view_path=None, view=None):
        """Page text as published in the view tree: same template, id alias.

        Relations are outgoing and incoming edges mixed together: a reader who
        lands on an older page still sees newer pages that point at it. When
        ``view_path`` is known, evidence also links to the raw copy and source,
        giving the reader a clickable page → raw → source chain. Pass ``view``
        from `view_snapshot` when rendering many pages in one push; without it
        this builds the naming-only snapshot for the single call.
        """
        outgoing, incoming = self.links_for(record["id"])
        links = sorted(set(outgoing) | set(incoming))
        if view is None:
            view = self.view_names(record)
        entry = view["page_of"].get(record["id"])
        if view_path:
            path = view_path
        elif entry is not None:
            path = entry[1]
        else:
            path = self.view_repo_path(self.view_relpath(record))
        page_of = view["page_of"]
        raw_of = {}
        for key in record["meta"].get("sources") or []:
            row = self.source_row(key)
            if row is not None and row["raw"]:
                raw_of[key] = row["raw"]
        return render_page(
            record["meta"], record["body"], aliases=[record["id"]], links=links,
            view_path=path, raw_of=raw_of, page_of=page_of,
        )

    def _prepared(self, page, meta, body):
        """Normalize one revision exactly as it is stored, without writing it.

        `write_rev` and `rev_digest` must agree byte for byte: the digest is what
        tells a replayed submit (page already holds this text) apart from a real
        conflict (somebody else wrote the page), and only the first may close a
        task quietly.
        """
        record = self.page_record(page)
        body = split_relations(body)
        meta = dict(meta)
        meta["id"] = page
        # Add-only at the storage boundary: no caller (submit, import, restore,
        # sync, link) can silently drop an edge, because there is no delete command.
        existing = (record or {}).get("meta", {}).get("links") or []
        links = normalize_links(list(meta.get("links") or []) + list(existing))
        meta["links"] = [link for link in links if link != page]
        meta["sources"] = sorted(set(meta.get("sources") or []))
        meta["source_digests"] = {
            key: (self.source_row(key)["raw_digest"] if self.source_row(key) else "")
            for key in meta["sources"]
        }
        meta["updated"] = date.today().isoformat()
        meta["status"] = self.computed_status(meta)
        canonical = json.dumps(
            {
                "title": meta.get("title"),
                "type": meta.get("type"),
                "summary": meta.get("summary"),
                "sources": meta["sources"],
                "links": meta["links"],
                "evidence": meta.get("evidence") or [],
                "boundaries": meta.get("boundaries") or {},
                "body": body,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return record, meta, body, digest_text(canonical)

    def rev_digest(self, page, meta, body):
        """The digest this revision would get, without writing it."""
        return self._prepared(page, meta, body)[3]

    def latest_digest(self, page):
        row = self.latest_rev_row(page)
        return (row["digest"] or "") if row else ""

    def write_rev(self, page, meta, body, origin):
        record, meta, body, digest = self._prepared(page, meta, body)
        rev = (record["rev"] if record else 0) + 1
        text = render_page(meta, body)
        render_digest = digest_text(text)
        # R1：view_digest/view_path 是"上一次发布出去的事实"，不是本行文本的摘要。
        # 新行先继承上一版；只有 sync_view 把文件写成功之后才改它。
        view_digest = record["view_digest"] if record else ""
        view_path = record["view_path"] if record else ""
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO page_revs
                (page, rev, meta, body, digest, render_digest, view_digest, view_path,
                 origin, accepted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    page, rev, json.dumps(meta, ensure_ascii=False, sort_keys=True),
                    body, digest, render_digest, view_digest, view_path,
                    origin, now_iso(),
                ),
            )
            self.rebuild_links(page, meta["links"])
        return rev

    def rebuild_links(self, page_id, links):
        with self.conn:
            self.conn.execute("DELETE FROM links WHERE src = ?", (page_id,))
            for target in normalize_links(links):
                if target == page_id:
                    continue
                self.conn.execute(
                    "INSERT OR IGNORE INTO links (src, dst) VALUES (?, ?)",
                    (page_id, target),
                )

    def rebuild_all_links(self):
        # Read the fallback (old rows have no meta.links) before deleting the
        # index, otherwise the snapshot used for the rebuild would be empty.
        records = self.all_pages()
        with self.conn:
            self.conn.execute("DELETE FROM links")
        for record in records:
            self.rebuild_links(record["id"], record["meta"].get("links") or [])

    def links_for(self, page_id):
        outgoing = [
            row["dst"] for row in self.conn.execute(
                "SELECT dst FROM links WHERE src = ? ORDER BY dst", (page_id,)
            )
        ]
        incoming = [
            row["src"] for row in self.conn.execute(
                "SELECT src FROM links WHERE dst = ? ORDER BY src", (page_id,)
            )
        ]
        return outgoing, incoming

"""页面记录、修订与链接索引（账本层）；文本渲染在 page_render.py，发布命名在 view_naming.py。"""

from __future__ import annotations

import json
from datetime import date

from util import digest_text, norm_key, now_iso
from view_naming import names_from_ledger, page_names_from, view_name, view_targets

# 文本层在 page_render.py；这里再出口给 `from pages import render_page` 等旧位置。
from page_render import (
    EVIDENCE_HEADING, EVIDENCE_LINK_ROW, EVIDENCE_ROW, RELATION_HEADING,
    RELATION_HEADING_RE, meta_mismatch, normalize_links, render_page,
    split_evidence, split_relations,
)


class PagesMixin:
    """页面记录、修订与链接索引；由 Wiki 组合，不自带初始化。"""

    def latest_rev_row(self, page_id):
        return self.conn.execute(
            "SELECT * FROM page_revs WHERE page = ? ORDER BY rev DESC LIMIT 1",
            (page_id,),
        ).fetchone()

    def _max_rev(self, page_id):
        row = self.conn.execute(
            "SELECT MAX(rev) AS top FROM page_revs WHERE page = ?", (page_id,)
        ).fetchone()
        return (row["top"] or 0) if row else 0

    def page_record(self, page_id):
        """The live page, or None: a tombstone revision means the page was retired."""
        row = self.latest_rev_row(page_id)
        if not row or row["origin"] == "delete":
            return None
        return self._page_row_to_record(row)

    def _page_row_to_record(self, row):
        """One ledger row as a page record, including the published view facts."""
        meta = json.loads(row["meta"])
        # Older revisions stored edges only in the links index. Read them back
        # once so every later write migrates the page to meta.links naturally.
        if "links" not in meta:
            meta["links"] = self.links_for(row["page"])[0]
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
            AND r.origin <> 'delete'
            ORDER BY r.page
            """
        ).fetchall()
        return [self._page_row_to_record(row) for row in rows]

    def delete_page(self, page_id):
        """Retire a page no source or relation can justify keeping, history kept.

        The tombstone is an ordinary revision with origin `delete`: `page restore --rev N`
        still finds every earlier revision, so a retirement is reversible.
        Retiring a page twice is a no-op: the latest revision is already a tombstone.
        """
        record = self.page_record(page_id)
        if record is None:
            return False
        open_task = self.conn.execute(
            "SELECT 1 FROM tasks WHERE subject = ? AND state IN ('queued', 'leased')",
            (page_id,),
        ).fetchone()
        if open_task:
            return False
        meta = record["meta"]
        tombstone = {
            "title": meta.get("title"),
            "type": meta.get("type"),
            "summary": meta.get("summary"),
            "sources": meta.get("sources") or [],
            "source_digests": meta.get("source_digests") or {},
            "evidence": meta.get("evidence") or [],
            "boundaries": meta.get("boundaries") or {},
            "links": [],
            "deleted": True,
        }
        self.write_rev(page_id, tombstone, "", "delete")
        if self.config["publish"]["enabled"]:
            # 推送只遍历在账页面，删掉副本要在这里做；旧发布的路径也算，防改名残留。
            for relpath in filter(None, (record["view_path"], self.view_relpath(record))):
                try:
                    (self.publish_dir / relpath).unlink()
                except FileNotFoundError:
                    pass
        with self.conn:
            self.conn.execute("DELETE FROM links WHERE dst = ?", (page_id,))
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
            for row in self.conn.execute(
                """
                SELECT r.page FROM page_revs r
                WHERE r.rev = (SELECT MAX(x.rev) FROM page_revs x WHERE x.page = r.page)
                AND r.origin <> 'delete'
                """
            )
        }

    def computed_status(self, meta, sources=None):
        """A page is stale when any cited source changed or vanished."""
        snapshot = meta.get("source_digests") or {}
        for key in meta.get("sources") or []:
            row = self.source_row(key) if sources is None else sources.get(key)
            if row is None or row["status"] in ("missing", "failed", "unsupported", "oversize"):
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
        if view is not None and "relations" in view:
            links = view["relations"].get(record["id"], [])
        else:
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
            if "raw_of" in view:
                raw = view["raw_of"].get(key)
            else:
                row = self.source_row(key)
                raw = row["raw"] if row is not None else ""
            if raw:
                raw_of[key] = raw
        return render_page(
            record["meta"], record["body"], aliases=[record["id"]], links=links,
            view_path=path, raw_of=raw_of, page_of=page_of,
        )

    def _prepared(self, page, meta, body, origin=""):
        """Normalize one revision exactly as it is stored, without writing it.

        `write_rev` and `rev_digest` must agree byte for byte: the digest is what
        tells a replayed submit (page already holds this text) apart from a real
        conflict (somebody else wrote the page), and only the first may close a
        task quietly.

        A tombstone (`origin == "delete"`) is the one revision that does not merge
        the previous edges: it retires the page, so it must not keep its links.
        """
        record = self.page_record(page)
        body = split_relations(body)
        meta = dict(meta)
        meta.pop("deleted", None)
        meta["id"] = page
        # Add-only at the storage boundary: no caller (submit, import, restore,
        # sync, link) can silently drop an edge; the tombstone below is the only exit.
        existing = [] if origin == "delete" else (record or {}).get("meta", {}).get("links") or []
        links = normalize_links(list(meta.get("links") or []) + list(existing))
        if origin == "delete":
            meta["deleted"] = True
        meta["links"] = [link for link in links if link != page]
        meta["sources"] = sorted(set(meta.get("sources") or []))
        meta["source_digests"] = {
            key: (self.source_row(key)["raw_digest"] if self.source_row(key) else "")
            for key in meta["sources"]
        }
        meta["updated"] = date.today().isoformat()
        meta["status"] = self.computed_status(meta)
        fields = {
            "title": meta.get("title"),
            "type": meta.get("type"),
            "summary": meta.get("summary"),
            "sources": meta["sources"],
            "links": meta["links"],
            "evidence": meta.get("evidence") or [],
            "boundaries": meta.get("boundaries") or {},
            "body": body,
        }
        if meta.get("deleted"):
            # 只有墓碑带这一位：活页的规范化哈希保持不变，墓碑与同元数据的空页区分开。
            fields["deleted"] = True
        canonical = json.dumps(fields, sort_keys=True, ensure_ascii=False)
        return record, meta, body, digest_text(canonical)

    def rev_digest(self, page, meta, body):
        """The digest this revision would get, without writing it."""
        return self._prepared(page, meta, body)[3]

    def latest_digest(self, page):
        row = self.latest_rev_row(page)
        return (row["digest"] or "") if row else ""

    def write_rev(self, page, meta, body, origin):
        record, meta, body, digest = self._prepared(page, meta, body, origin)
        # 修订号取 MAX(rev)+1：墓碑之后 page_record 是 None，靠它数号会退回 1 撞主键。
        rev = self._max_rev(page) + 1
        text = render_page(meta, body)
        render_digest = digest_text(text)
        # R1：view_digest/view_path 是"上一次发布出去的事实"，不是本行文本的摘要。
        # 新行先继承上一版；只有 sync_view 把文件写成功之后才改它。墓碑代表副本已删，
        # 所以不继承，免得账本声称一个不存在的文件已经发布。
        if origin == "delete":
            view_digest = view_path = ""
        else:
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

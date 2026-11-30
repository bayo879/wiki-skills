"""Page text: the single renderer for ledger bodies and published view copies.

Kept out of `pages.py` (ledger revisions) because both directions need it:
`render_page` produces the stored `render_digest` and the view copy, while
`split_evidence` and `meta_mismatch` read a hand-edited copy back. Nothing here
touches the database.
"""

from __future__ import annotations

import posixpath
import re

from frontmatter import yaml_scalar
from util import PROVENANCE_HEADING, PROVENANCE_MARKER, split_provenance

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

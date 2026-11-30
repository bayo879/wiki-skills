"""Page creation, chained claims, evidence checks and publication cache safety."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cli
from errors import WikiError
from frontmatter import split_frontmatter
from ledger import Wiki
from ledger.schema import ensure_columns
from tasks import skeleton_body
from util import savepoint


QUOTE = "The project owner reviews delivery milestones every month."


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.previous = Path.cwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, self.previous)
        self.root = Path.cwd()

    def command(self, *args, expected=0):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main([*args, "--json"])
        report = json.loads(output.getvalue())
        self.assertEqual(code, expected, report)
        return report.get("data", report)

    def write_payload(self, task_id, content):
        Path(f".wiki/tasks/{task_id}/payload.json").write_text(
            json.dumps(content, ensure_ascii=False), encoding="utf-8",
        )

    def open_wiki(self):
        wiki = Wiki(self.root)
        wiki.ensure(push=False)
        self.addCleanup(wiki.close)
        return wiki


class PageHelpers:
    def queue_pages(self, pages=2):
        Path("source.txt").write_text((QUOTE + "\n") * 100, encoding="utf-8")
        self.command("ingest")
        route = self.command("next", "--owner", "writer")["tasks"][0]
        self.command("query", "--task", route["id"], "milestone", "--owner", "writer")
        self.write_payload(route["id"], {"decisions": [
            {"source": "source.txt", "action": "new", "page": f"project-{number}",
             "title": f"Project {number}", "type": "concept", "links": [], "reason": "Independent topic"}
            for number in range(pages)
        ]})
        return self.command("submit", route["id"], "--next", "--owner", "writer")

    def fill_page(self, task, **changes):
        content = dict(task["template"])
        content.update({
            "summary": "Milestones are reviewed monthly.",
            "body": skeleton_body("concept") + "Monthly review.",
            "evidence": [{"source": "source.txt", "quote": QUOTE} for _ in range(10)],
            "boundaries": {"covered": "Milestones", "not_covered": "Other projects"},
        })
        content.update(changes)
        self.write_payload(task["id"], content)


class PageCreationTests(PageHelpers, WorkspaceTest):
    def test_submit_next_creates_publishes_and_drains_one_task_at_a_time(self):
        result = self.queue_pages()
        self.assertEqual(result["next"]["count"], 1)
        first = result["next"]["tasks"][0]
        self.fill_page(first)
        result = self.command("submit", first["id"], "--next", "--owner", "writer")
        self.assertEqual(result["next"]["count"], 1)
        self.assertEqual(len(list(Path("wiki/pages").rglob("*.md"))), 1)
        page = self.command("query", "--page", first["template"]["page"])
        self.assertIn("Monthly review", page["body"])
        second = result["next"]["tasks"][0]
        self.assertNotEqual(first["id"], second["id"])
        self.fill_page(second)
        result = self.command("submit", second["id"], "--next", "--owner", "writer")
        self.assertEqual(result["next"]["count"], 0)
        self.assertNotIn("error", result["next"])
        self.assertTrue(result["next"]["complete"])
        self.assertEqual(result["next"]["state"], "complete")
        self.assertEqual(len(list(Path("wiki/pages").rglob("*.md"))), 2)
        wiki = self.open_wiki()
        self.assertEqual(wiki.task_counts()["open"], 0)
        self.assertEqual(wiki.source_row("source.txt")["status"], "done")

    def test_evidence_reads_one_source_once_for_many_quotes(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.fill_page(task)
        original = Wiki.source_body
        with mock.patch.object(Wiki, "source_body", autospec=True, side_effect=original) as read:
            self.command("submit", task["id"], "--owner", "writer")
        self.assertEqual(read.call_count, 1)

    def test_invalid_evidence_does_not_publish_or_advance(self):
        task = self.queue_pages()["next"]["tasks"][0]
        self.fill_page(task, evidence=[{"source": "source.txt", "quote": "Fabricated claim"}])
        result = self.command("submit", task["id"], "--next", "--owner", "writer", expected=2)
        self.assertEqual(result["error"]["code"], "E_EVIDENCE_NOT_FOUND")
        wiki = self.open_wiki()
        self.assertEqual(wiki.task_row(task["id"])["state"], "queued")
        self.assertEqual(wiki.leased_tasks(), [])
        self.assertEqual(wiki.page_ids(), set())

    def test_source_drift_is_still_rejected(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.fill_page(task)
        Path("source.txt").write_text("Changed source", encoding="utf-8")
        result = self.command("submit", task["id"], "--next", "--owner", "writer", expected=3)
        self.assertEqual(result["error"]["code"], "E_SOURCE_DRIFT")
        self.assertEqual(self.open_wiki().page_ids(), set())

    def test_foreign_owner_cannot_submit_or_claim(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.fill_page(task)
        result = self.command("submit", task["id"], "--next", "--owner", "other", expected=3)
        self.assertEqual(result["error"]["code"], "E_TASK_FOREIGN")

    def test_next_failure_does_not_hide_successful_submit(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.fill_page(task)
        error = WikiError("E_STATE", "cannot claim next", "run next again", 3)
        with mock.patch("cli.submit.next_task_data", side_effect=error):
            result = self.command("submit", task["id"], "--next", "--owner", "writer")
        self.assertEqual(result["rev"], 1)
        self.assertEqual(result["next"]["error"]["code"], "E_STATE")
        self.assertIsNotNone(self.open_wiki().page_record(task["template"]["page"]))

    def test_publication_failure_keeps_saved_revision_and_is_retryable(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.fill_page(task)
        stderr = io.StringIO()
        with mock.patch.object(Wiki, "sync_view", side_effect=OSError("disk unavailable")), \
             contextlib.redirect_stderr(stderr):
            result = self.command("submit", task["id"], "--next", "--owner", "writer")
        self.assertEqual(result["publish_error"]["code"], "E_PUBLISH")
        self.assertEqual(result["next"]["count"], 0)
        self.assertFalse(result["next"]["complete"])
        wiki = self.open_wiki()
        self.assertEqual(wiki.task_row(task["id"])["state"], "accepted")
        self.assertEqual(wiki.page_record(task["template"]["page"])["rev"], 1)
        self.command("status", "--brief")
        self.assertEqual(len(list(Path("wiki/pages").rglob("*.md"))), 1)

    def test_plain_submit_does_not_claim_next(self):
        task = self.queue_pages()["next"]["tasks"][0]
        self.fill_page(task)
        result = self.command("submit", task["id"], "--owner", "writer")
        self.assertNotIn("next", result)
        self.assertEqual(self.command("next", "--owner", "writer")["count"], 1)

    def test_page_task_index_only_includes_related_pages(self):
        result = self.queue_pages(2)
        task = result["next"]["tasks"][0]
        self.assertEqual(task["work"]["page_index_scope"], "related")
        self.assertEqual(task["work"]["page_index"], [])
        self.fill_page(task)
        result = self.command("submit", task["id"], "--next", "--owner", "writer")
        next_task = result["next"]["tasks"][0]
        self.assertEqual(next_task["work"]["page_index"], [])


class TaskRecoveryTests(PageHelpers, WorkspaceTest):
    def route(self, decisions):
        Path("source.txt").write_text(QUOTE, encoding="utf-8")
        self.command("ingest")
        route = self.command("next")["tasks"][0]
        self.command("query", "--task", route["id"], "milestone")
        self.write_payload(route["id"], {"decisions": decisions})
        return route

    def decision(self, page, links=()):
        return {"source": "source.txt", "action": "new", "page": page,
                "title": page, "type": "concept", "links": list(links), "reason": "Independent topic"}

    def test_links_are_scheduled_target_first_regardless_of_route_order(self):
        route = self.route([self.decision("page-a", ["page-b"]), self.decision("page-b")])
        result = self.command("submit", route["id"], "--next")
        target = result["next"]["tasks"][0]
        self.assertEqual(target["template"]["page"], "page-b")
        self.fill_page(target)
        result = self.command("submit", target["id"], "--next")
        dependent = result["next"]["tasks"][0]
        self.assertEqual(dependent["template"]["page"], "page-a")
        self.fill_page(dependent)
        result = self.command("submit", dependent["id"], "--next")
        self.assertTrue(result["next"]["complete"])
        self.assertEqual(self.open_wiki().links_for("page-a")[0], ["page-b"])

    def test_link_cycles_are_rejected_before_any_page_is_queued(self):
        route = self.route([self.decision("page-a", ["page-b"]), self.decision("page-b", ["page-a"])])
        result = self.command("submit", route["id"], expected=2)
        self.assertEqual(result["error"]["code"], "E_LINK_CYCLE")
        wiki = self.open_wiki()
        self.assertEqual(wiki.task_counts()["page"], 0)
        self.assertEqual(wiki.task_row(route["id"])["state"], "queued")
        retry = self.command("next")["tasks"][0]
        self.write_payload(retry["id"], {"decisions": [
            self.decision("page-a", ["page-b"]), self.decision("page-b")]})
        result = self.command("submit", retry["id"], "--next")
        self.assertEqual(result["next"]["tasks"][0]["template"]["page"], "page-b")

    def test_multilevel_dependency_chain_drains(self):
        route = self.route([self.decision("page-a", ["page-b"]),
                            self.decision("page-b", ["page-c"]), self.decision("page-c")])
        result = self.command("submit", route["id"], "--next")
        for page in ("page-c", "page-b", "page-a"):
            task = result["next"]["tasks"][0]
            self.assertEqual(task["template"]["page"], page)
            self.fill_page(task)
            result = self.command("submit", task["id"], "--next")
        self.assertTrue(result["next"]["complete"])

    def test_empty_queue_after_source_drift_is_not_complete_and_can_recover(self):
        Path("source.txt").write_text(QUOTE, encoding="utf-8")
        self.command("ingest")
        Path("source.txt").write_text(QUOTE + " Changed.", encoding="utf-8")
        result = self.command("next")
        self.assertEqual(result["count"], 0)
        self.assertFalse(result["complete"])
        self.assertEqual(result["action"], "ingest")
        self.assertEqual(result["progress"]["pending"], ["source.txt"])
        self.assertFalse(self.command("status")["complete"])
        self.command("ingest")
        self.assertEqual(self.command("next")["count"], 1)

    def test_changed_source_cannot_be_skipped_by_a_stale_route(self):
        route = self.route([{"source": "source.txt", "action": "skip", "reason": "No new facts"}])
        Path("source.txt").write_text("A different document", encoding="utf-8")
        result = self.command("submit", route["id"], "--next", expected=3)
        self.assertEqual(result["error"]["code"], "E_SOURCE_DRIFT")
        wiki = self.open_wiki()
        self.assertEqual(wiki.task_row(route["id"])["state"], "expired")
        self.assertEqual(wiki.source_row("source.txt")["status"], "pending")

    def test_known_parse_failure_prevents_false_completion(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.fill_page(task)
        Path("broken.docx").write_bytes(b"not a zip")
        result = self.command("submit", task["id"], "--next", "--owner", "writer")
        self.assertTrue(result["next"]["complete"])
        self.command("ingest", expected=1)
        result = self.command("next")
        self.assertEqual(result["count"], 0)
        self.assertFalse(result["complete"])
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["progress"]["failed"], ["broken.docx"])

    def test_empty_workspace_does_not_claim_a_knowledge_base_is_complete(self):
        self.command("ingest")
        result = self.command("next")
        self.assertEqual(result["count"], 0)
        self.assertFalse(result["complete"])

    def test_existing_blocked_task_is_reported_without_claiming_it_repeatedly(self):
        task = self.queue_pages(1)["next"]["tasks"][0]
        self.command("release", task["id"])
        wiki = self.open_wiki()
        wiki.attach_page_links(task["id"], ["missing-page"])
        result = self.command("next")
        self.assertEqual(result["count"], 0)
        self.assertFalse(result["complete"])
        self.assertEqual(result["state"], "blocked")
        self.assertEqual(result["action"], "resolve_links")
        self.assertEqual(result["blocked"], [{"page": task["template"]["page"],
                                              "waiting_for": ["missing-page"]}])
        self.assertEqual(wiki.task_row(task["id"])["attempts"], 1)


class ViewCacheTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        Path("source.txt").write_text(QUOTE, encoding="utf-8")
        self.command("ingest")
        self.wiki = self.open_wiki()
        self.meta = {
            "title": "Project", "type": "concept", "summary": "Monthly review.",
            "sources": ["source.txt"], "evidence": [{"source": "source.txt", "quote": QUOTE}],
            "boundaries": {"covered": "Milestones", "not_covered": "Other projects"}, "links": [],
        }
        self.wiki.write_rev("project", self.meta, "## Conclusion\n\nMonthly review.", "test")
        self.wiki.sync_view()

    def published_path(self, page="project"):
        return self.wiki.publish_dir / self.wiki.page_record(page)["view_path"]

    def test_unchanged_page_does_not_render(self):
        with mock.patch.object(self.wiki, "view_text", wraps=self.wiki.view_text) as render:
            self.wiki.sync_view()
        render.assert_not_called()

    def test_changed_same_size_file_is_preserved_even_with_restored_mtime(self):
        path = self.published_path()
        stat = path.stat()
        text = path.read_text(encoding="utf-8").replace("Monthly review.", "Yearly review..")
        path.write_text(text, encoding="utf-8")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        events = self.wiki.sync_view()
        self.assertEqual(path.read_text(encoding="utf-8"), text)
        self.assertTrue(any("edited by hand" in event for event in events))

    def test_missing_file_is_rebuilt(self):
        path = self.published_path()
        text = path.read_text(encoding="utf-8")
        path.unlink()
        self.wiki.sync_view()
        self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_source_status_change_invalidates_cache(self):
        self.wiki.set_source_status("source.txt", "missing")
        self.wiki.sync_view()
        meta, _ = split_frontmatter(self.published_path().read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "stale")

    def test_title_rename_and_backlinks_invalidate_dependents(self):
        self.wiki.write_rev("related", dict(self.meta, title="Related", links=["project"]), "Related body.", "test")
        self.wiki.sync_view()
        self.assertIn("Related", self.published_path().read_text(encoding="utf-8"))
        old_path = self.published_path("related")
        self.wiki.write_rev("related", dict(self.meta, title="Renamed", links=["project"]), "Related body.", "test")
        self.wiki.sync_view()
        self.assertFalse(old_path.exists())
        self.assertIn("Renamed", self.published_path().read_text(encoding="utf-8"))
        self.assertNotIn("Related]", self.published_path().read_text(encoding="utf-8"))

    def test_raw_path_change_updates_evidence_link(self):
        with self.wiki.conn:
            self.wiki.conn.execute("UPDATE sources SET raw = 'wiki/raw/renamed.md' WHERE key = 'source.txt'")
        self.wiki.sync_view()
        self.assertIn("raw/renamed.md", self.published_path().read_text(encoding="utf-8"))

    def test_corrupt_or_deleted_cache_is_rebuilt(self):
        cache = self.wiki.wiki_dir / "view-cache.json"
        for text in ("broken JSON", '[]', '{"version": 1, "pages": null}'):
            cache.write_text(text, encoding="utf-8")
            self.wiki.sync_view()
            self.assertIn("project", json.loads(cache.read_text(encoding="utf-8"))["pages"])
        cache.unlink()
        self.wiki.sync_view()
        self.assertTrue(cache.is_file())

    def test_stateless_cache_rebuild_has_same_output(self):
        expected = self.published_path().read_bytes()
        (self.wiki.wiki_dir / "view-cache.json").unlink()
        self.wiki.sync_view()
        self.assertEqual(self.published_path().read_bytes(), expected)

    def test_reparse_failure_keeps_last_good_page_and_raw_but_marks_stale(self):
        raw = self.root / self.wiki.source_row("source.txt")["raw"]
        old_raw = raw.read_bytes()
        Path("source.txt").write_text(QUOTE + " New revision.", encoding="utf-8")
        with mock.patch("cli.ingest.extract_text", side_effect=ValueError("Cannot parse")):
            result = self.command("ingest", expected=1)
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(self.wiki.source_row("source.txt")["status"], "failed")
        self.assertEqual(raw.read_bytes(), old_raw)
        self.assertEqual(self.wiki.page_record("project")["meta"]["status"], "stale")
        meta, _ = split_frontmatter(self.published_path().read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "stale")
        result = self.command("next")
        self.assertFalse(result["complete"])
        self.assertEqual(result["progress"]["failed"], ["source.txt"])
        self.command("ingest")
        self.assertEqual(self.wiki.source_row("source.txt")["status"], "pending")
        self.assertEqual(self.command("next")["count"], 1)

    def test_raw_body_edit_requeues_done_source_without_overwriting_user_text(self):
        self.wiki.set_source_status("source.txt", "done")
        for row in self.wiki.open_tasks():
            self.wiki.expire_task(row["id"], "test setup")
        self.wiki.set_source_status("source.txt", "done")
        raw = self.root / self.wiki.source_row("source.txt")["raw"]
        edited = raw.read_text(encoding="utf-8").replace(QUOTE, QUOTE + " Additional fact.")
        raw.write_text(edited, encoding="utf-8")
        result = self.command("ingest")
        self.assertEqual(result["pending"], ["source.txt"])
        self.assertEqual(len(result["queued_tasks"]), 1)
        self.assertEqual(raw.read_text(encoding="utf-8"), edited)
        self.assertEqual(self.wiki.page_record("project")["meta"]["status"], "stale")
        self.assertEqual(self.command("next")["count"], 1)

    def test_raw_frontmatter_edit_does_not_requeue_a_done_source(self):
        for row in self.wiki.open_tasks():
            self.wiki.expire_task(row["id"], "test setup")
        self.wiki.set_source_status("source.txt", "done")
        raw = self.root / self.wiki.source_row("source.txt")["raw"]
        raw.write_text(raw.read_text(encoding="utf-8").replace("status: raw", "status: edited"), encoding="utf-8")
        result = self.command("ingest")
        self.assertEqual(result["pending_total"], 0)
        self.assertEqual(result["queued_tasks"], [])
        self.assertEqual(self.wiki.page_record("project")["meta"]["status"], "stable")


class TransactionTests(unittest.TestCase):
    def test_nested_enqueue_savepoints_rollback_all_queue_writes(self):
        from ledger.schema import create_schema

        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        create_schema(conn)
        wiki = Wiki(Path.cwd())
        wiki.conn = conn
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            with savepoint(conn):
                wiki.enqueue_task("route", "raw-1", {"sources": []})
                wiki.enqueue_task("route", "raw-2", {"sources": []})
                raise RuntimeError("interrupted")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
        wiki.enqueue_task("route", "raw-3", {"sources": []})
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)

    def test_lookup_indexes_added_to_existing_ledger(self):
        from ledger.schema import create_schema

        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        create_schema(conn)
        ensure_columns(conn)
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        self.assertTrue({"sources_raw_id", "tasks_open_subject"} <= names)


if __name__ == "__main__":
    unittest.main()

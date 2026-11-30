"""Document extraction and ingestion regression tests, using isolated workspaces."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import cli
import cli.ingest as cli_ingest
import documents
import ingest
from errors import WikiError


W = documents.W[1:-1]
A = documents.A[1:-1]
P = documents.P[1:-1]
S = documents.S[1:-1]
R = documents.R[1:-1]
REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def write_zip(path, parts):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return path


def word_parts():
    return {
        "word/document.xml": f'''<w:document xmlns:w="{W}"><w:body>
          <w:p><w:r><w:t>Plan &amp; </w:t></w:r><w:r><w:t>scope</w:t><w:tab/>
          <w:t>2026</w:t><w:br/><w:t>Next line</w:t></w:r></w:p>
          <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Owner</w:t></w:r></w:p></w:tc>
          <w:tc><w:p><w:r><w:t>Alice</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
        </w:body></w:document>''',
        "word/header1.xml": f'<w:hdr xmlns:w="{W}"><w:p><w:r><w:t>Header</w:t></w:r></w:p></w:hdr>',
        "word/footer1.xml": f'<w:ftr xmlns:w="{W}"><w:p><w:r><w:t>Footer</w:t></w:r></w:p></w:ftr>',
        "word/footnotes.xml": f'''<w:footnotes xmlns:w="{W}">
          <w:footnote w:type="separator"><w:p><w:r><w:t>SKIP</w:t></w:r></w:p></w:footnote>
          <w:footnote w:id="1"><w:p><w:r><w:t>Footnote</w:t></w:r></w:p></w:footnote>
        </w:footnotes>''',
    }


def slide_parts():
    return {
        "ppt/presentation.xml": f'''<p:presentation xmlns:p="{P}" xmlns:r="{R}">
          <p:sldIdLst><p:sldId id="257" r:id="rId2"/><p:sldId id="256" r:id="rId1"/>
          </p:sldIdLst></p:presentation>''',
        "ppt/_rels/presentation.xml.rels": f'''<Relationships xmlns="{REL}">
          <Relationship Id="rId1" Target="slides/slide1.xml" Type="{R}/slide"/>
          <Relationship Id="rId2" Target="/ppt/slides/slide2.xml" Type="{R}/slide"/>
        </Relationships>''',
        "ppt/slides/slide1.xml": f'''<p:sld xmlns:p="{P}" xmlns:a="{A}">
          <p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Second</a:t></a:r></a:p>
          </p:txBody></p:sp></p:spTree></p:cSld></p:sld>''',
        "ppt/slides/slide2.xml": f'''<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree>
          <p:grpSp><p:sp><p:txBody><a:p><a:r><a:t>First</a:t></a:r><a:br/>
          <a:r><a:t>line</a:t></a:r></a:p></p:txBody></p:sp></p:grpSp>
          <p:graphicFrame><a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>Cost</a:t></a:r>
          </a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>100</a:t></a:r></a:p>
          </a:txBody></a:tc></a:tr></a:tbl></p:graphicFrame>
        </p:spTree></p:cSld></p:sld>''',
        "ppt/slides/_rels/slide2.xml.rels": f'''<Relationships xmlns="{REL}">
          <Relationship Id="n" Target="../notesSlides/notesSlide2.xml" Type="{R}/notesSlide"/>
          <Relationship Id="ext" Target="https://example.com" TargetMode="External" Type="link"/>
        </Relationships>''',
        "ppt/notesSlides/notesSlide2.xml": f'''<p:notes xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree>
          <p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr>
          <p:txBody><a:p><a:r><a:t>Speaker note</a:t></a:r></a:p></p:txBody></p:sp>
          <p:sp><p:nvSpPr><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr>
          <p:txBody><a:p><a:r><a:t>SKIP PAGE NUMBER</a:t></a:r></a:p></p:txBody></p:sp>
        </p:spTree></p:cSld></p:notes>''',
    }


def sheet_parts():
    return {
        "xl/workbook.xml": f'''<workbook xmlns="{S}" xmlns:r="{R}"><sheets>
          <sheet name="Budget" sheetId="1" r:id="sheet"/></sheets></workbook>''',
        "xl/_rels/workbook.xml.rels": f'''<Relationships xmlns="{REL}">
          <Relationship Id="sheet" Target="worksheets/sheet1.xml" Type="{R}/worksheet"/>
        </Relationships>''',
        "xl/sharedStrings.xml": f'<sst xmlns="{S}"><si><r><t>Pro</t></r><r><t>duct</t></r></si></sst>',
        "xl/worksheets/sheet1.xml": f'''<worksheet xmlns="{S}"><sheetData><row r="1">
          <c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>Alpha</t></is></c>
          <c r="D1" t="b"><v>1</v></c><c r="E1"><v>0</v></c>
          <c r="F1"><f>1+2</f><v>3</v></c><c r="G1"><f>SUM(E1:F1)</f></c>
        </row></sheetData></worksheet>''',
    }


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_docx_structure_and_supplemental_text(self):
        path = write_zip(self.root / "plan.docx", word_parts())
        text, parser = ingest.extract_text(path, path.read_bytes())
        self.assertEqual(parser, "docx")
        self.assertIn("Plan & scope\t2026\nNext line", text)
        self.assertIn("Owner\tAlice", text)
        for value in ("Header", "Footer", "Footnote"):
            self.assertIn(value, text)
        self.assertNotIn("SKIP", text)

    def test_pptx_uses_presentation_order_tables_and_notes(self):
        path = write_zip(self.root / "plan.PPTX", slide_parts())
        text, parser = ingest.extract_text(path, path.read_bytes())
        self.assertEqual(parser, "pptx")
        self.assertIn("## Slide 1\n\nFirst\nline", text)
        self.assertIn("Cost\t100", text)
        self.assertIn("### Notes\n\nSpeaker note", text)
        self.assertIn("## Slide 2\n\nSecond", text)
        self.assertNotIn("SKIP PAGE NUMBER", text)

    def test_image_only_pptx_does_not_invent_text(self):
        parts = slide_parts()
        for name in ("ppt/slides/slide1.xml", "ppt/slides/slide2.xml"):
            parts[name] = f'<p:sld xmlns:p="{P}"><p:cSld><p:spTree/></p:cSld></p:sld>'
        del parts["ppt/slides/_rels/slide2.xml.rels"]
        path = write_zip(self.root / "images.pptx", parts)
        self.assertEqual(ingest.extract_text(path, path.read_bytes()), ("", "pptx"))

    def test_xlsx_strings_positions_and_cached_formulas(self):
        path = write_zip(self.root / "budget.xlsx", sheet_parts())
        text, parser = ingest.extract_text(path, path.read_bytes())
        self.assertEqual(parser, "xlsx")
        self.assertIn("## Budget", text)
        for value in ("A1: Product", "C1: Alpha", "D1: TRUE", "E1: 0", "F1: 3", "G1: =SUM(E1:F1)"):
            self.assertIn(value, text)

    def test_office_parsers_reuse_bytes_without_reopening_source(self):
        for suffix, parts in ((".docm", word_parts()), (".pptm", slide_parts()), (".xlsm", sheet_parts())):
            path = write_zip(self.root / ("plan" + suffix), parts)
            data = path.read_bytes()
            path.unlink()
            self.assertTrue(ingest.extract_text(path, data)[0])

    def test_xml_size_limit_is_checked_before_decompression(self):
        path = write_zip(self.root / "plan.docx", word_parts())
        with mock.patch.object(documents, "MAX_XML_BYTES", 10):
            with self.assertRaisesRegex(ValueError, "too large"):
                ingest.extract_text(path, path.read_bytes())

    def test_legacy_missing_backend(self):
        with mock.patch.object(documents.shutil, "which", return_value=None):
            result = ingest.extract_text(self.root / "old.ppt", b"old", temp_dir=self.root / ".wiki/tmp")
        self.assertEqual(result, ("", ""))
        self.assertIn("LibreOffice", ingest.unsupported_hint(Path("old.ppt")))

    def test_legacy_direct_extractor_does_not_start_office(self):
        def which(name):
            return "/usr/bin/catppt" if name == "catppt" else None

        completed = subprocess.CompletedProcess([], 0, b"Slide text", b"")
        with mock.patch.object(documents.shutil, "which", side_effect=which), \
             mock.patch.object(documents.subprocess, "run", return_value=completed) as run:
            self.assertEqual(documents.legacy_to_text(self.root / "old.ppt", temp_dir=self.root),
                             ("Slide text", "catppt"))
            self.assertEqual(run.call_count, 1)

    def test_legacy_conversion_uses_local_temp_and_cleans_it(self):
        fixture = write_zip(self.root / "converted.pptx", slide_parts())
        tmp = self.root / ".wiki/tmp"

        def convert(args, **kwargs):
            output = Path(args[args.index("--outdir") + 1])
            self.assertEqual(output.parent, tmp.resolve())
            self.assertTrue(any(arg.startswith("-env:UserInstallation=file:") for arg in args))
            shutil.copyfile(fixture, output / "old.pptx")
            return subprocess.CompletedProcess(args, 0, b"", b"")

        with mock.patch.object(documents.shutil, "which", side_effect=lambda name: "/soffice" if name == "soffice" else None), \
             mock.patch.object(documents.subprocess, "run", side_effect=convert):
            text, parser = documents.legacy_to_text(self.root / "old.ppt", temp_dir=tmp)
        self.assertIn("First", text)
        self.assertEqual(parser, "libreoffice.pptx")
        self.assertEqual(list(tmp.iterdir()), [])

    def test_legacy_timeout_cleans_temp(self):
        tmp = self.root / ".wiki/tmp"
        with mock.patch.object(documents.shutil, "which", side_effect=lambda name: "/soffice" if name == "soffice" else None), \
             mock.patch.object(documents.subprocess, "run", side_effect=subprocess.TimeoutExpired("soffice", 45)):
            with self.assertRaisesRegex(WikiError, "exceeded"):
                documents.legacy_to_text(self.root / "old.ppt", temp_dir=tmp)
        self.assertEqual(list(tmp.iterdir()), [])

    def test_legacy_broken_install_is_not_success(self):
        with mock.patch.object(documents.shutil, "which", return_value="/soffice"), \
             mock.patch.object(documents.subprocess, "run", return_value=subprocess.CompletedProcess([], 127, b"", b"not found")):
            with self.assertRaisesRegex(WikiError, "conversion failed"):
                documents.legacy_to_text(self.root / "old.ppt", temp_dir=self.root / ".wiki/tmp")


class PDFTests(unittest.TestCase):
    def test_native_backend_uses_source_bytes(self):
        page = mock.Mock()
        page.get_text.return_value = "Native PDF text"
        document = mock.MagicMock()
        document.__enter__.return_value = document
        document.__iter__.return_value = iter([page])
        document.needs_pass = False
        backend = types.SimpleNamespace(open=mock.Mock(return_value=document))
        with mock.patch.dict(sys.modules, {"pymupdf": backend}), \
             mock.patch.object(ingest.subprocess, "run") as run:
            self.assertEqual(ingest.pdf_to_text(Path("plan.pdf"), b"pdf bytes"),
                             ("Native PDF text", "pymupdf"))
        backend.open.assert_called_once_with(stream=b"pdf bytes", filetype="pdf")
        page.get_text.assert_called_once_with(sort=True)
        run.assert_not_called()

    def test_pdftotext_fallback(self):
        with mock.patch.dict(sys.modules, {"pymupdf": None}), \
             mock.patch.object(ingest.shutil, "which", return_value="/pdftotext"), \
             mock.patch.object(ingest.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"PDF text", b"")) as run:
            self.assertEqual(ingest.pdf_to_text(Path("plan.pdf")), ("PDF text", "pdftotext"))
        self.assertEqual(run.call_args.kwargs["timeout"], 45)

    def test_pypdf_fallback(self):
        reader = types.SimpleNamespace(is_encrypted=False, pages=[types.SimpleNamespace(extract_text=lambda: "Fallback text")])
        module = types.SimpleNamespace(PdfReader=mock.Mock(return_value=reader))
        with mock.patch.dict(sys.modules, {"pymupdf": None, "pypdf": module}), \
             mock.patch.object(ingest.shutil, "which", return_value=None):
            self.assertEqual(ingest.pdf_to_text(Path("plan.pdf"), b"pdf"), ("Fallback text", "pypdf"))

    def test_no_pdf_backend_has_actionable_hint(self):
        with mock.patch.dict(sys.modules, {"pymupdf": None, "pypdf": None}), \
             mock.patch.object(ingest.shutil, "which", return_value=None):
            self.assertEqual(ingest.pdf_to_text(Path("plan.pdf")), ("", ""))
        self.assertIn("PyMuPDF", ingest.unsupported_hint(Path("plan.pdf")))

    def test_scan_does_not_repeat_other_backends(self):
        with mock.patch.dict(sys.modules, {"pymupdf": None}), \
             mock.patch.object(ingest.shutil, "which", return_value="/pdftotext"), \
             mock.patch.object(ingest.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")):
            self.assertEqual(ingest.pdf_to_text(Path("scan.pdf")), ("", "pdftotext"))
        self.assertIn("OCR", ingest.unsupported_hint(Path("scan.pdf"), "pdftotext"))

    def test_pdf_failure_is_not_silently_unsupported(self):
        with mock.patch.dict(sys.modules, {"pymupdf": None, "pypdf": None}), \
             mock.patch.object(ingest.shutil, "which", return_value="/pdftotext"), \
             mock.patch.object(ingest.subprocess, "run", side_effect=subprocess.TimeoutExpired("pdftotext", 45)):
            with self.assertRaises(WikiError):
                ingest.pdf_to_text(Path("bad.pdf"))


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.previous = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.previous)

    def run_ingest(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main(["ingest", "--json", *args])
        return code, json.loads(output.getvalue())

    def test_bad_file_isolated_duplicates_reused_and_incremental_skips(self):
        source = write_zip(self.root / "a.docx", word_parts())
        shutil.copyfile(source, self.root / "b.docx")
        write_zip(self.root / "slides.pptx", slide_parts())
        write_zip(self.root / "sheet.xlsx", sheet_parts())
        broken = self.root / "broken.docx"
        broken.write_bytes(b"not a ZIP")
        with mock.patch.object(cli_ingest, "extract_text", wraps=ingest.extract_text) as extract:
            code, report = self.run_ingest()
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        data = report["data"]
        self.assertEqual(len(data["ingested"]), 4)
        self.assertEqual(len(data["failed"]), 1)
        self.assertEqual(data["failed"][0]["key"], "broken.docx")
        self.assertEqual(extract.call_count, 4)
        raw_paths = {item["key"]: item["raw"] for item in data["ingested"]}
        self.assertEqual(raw_paths["a.docx"], raw_paths["b.docx"])
        self.assertEqual(len(data["queued_tasks"]), 3)
        self.assertTrue((self.root / raw_paths["slides.pptx"]).is_file())
        broken.unlink()
        with mock.patch.object(cli_ingest, "extract_text", side_effect=AssertionError("unchanged sources must not be parsed")) as extract:
            code, report = self.run_ingest()
        self.assertEqual(code, 0)
        self.assertEqual(len(report["data"]["unchanged"]), 4)
        self.assertEqual(report["data"]["ingested"], [])
        extract.assert_not_called()

    def test_only_does_not_mark_other_sources_missing(self):
        write_zip(self.root / "a.docx", word_parts())
        write_zip(self.root / "b.pptx", slide_parts())
        self.assertEqual(self.run_ingest()[0], 0)
        code, report = self.run_ingest("--only", "a.docx")
        self.assertEqual(code, 0)
        self.assertEqual(report["data"]["vanished"], [])

    def test_failed_source_can_be_fixed_and_retried(self):
        path = self.root / "plan.docx"
        path.write_bytes(b"broken")
        self.assertEqual(self.run_ingest()[0], 1)
        write_zip(path, word_parts())
        code, report = self.run_ingest("--only", "plan.docx")
        self.assertEqual(code, 0)
        self.assertEqual(len(report["data"]["ingested"]), 1)

    def test_dry_run_does_not_persist_state_and_reports_failures(self):
        write_zip(self.root / "a.pptx", slide_parts())
        (self.root / "broken.docx").write_bytes(b"bad")
        completed = subprocess.run(
            [sys.executable, str(SCRIPTS / "wiki.py"), "ingest", "--dry-run", "--json"],
            cwd=self.root, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(completed.returncode, 1, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(len(report["data"]["would_ingest"]), 1)
        self.assertEqual(len(report["data"]["failed"]), 1)
        self.assertFalse((self.root / ".wiki").exists())
        self.assertFalse((self.root / "wiki").exists())

    def test_cache_is_bounded_without_changing_output(self):
        for name, text in (("a.txt", "alpha"), ("b.txt", "bravo"), ("c.txt", "alpha")):
            (self.root / name).write_text(text, encoding="utf-8")
        with mock.patch.object(cli_ingest, "PARSE_CACHE_CHARS", 5), \
             mock.patch.object(cli_ingest, "extract_text", wraps=ingest.extract_text) as extract:
            code, report = self.run_ingest()
        self.assertEqual(code, 0)
        self.assertEqual(extract.call_count, 3)
        self.assertEqual(len(report["data"]["ingested"]), 3)

    def test_only_prunes_unrelated_directories(self):
        Path("selected/nested").mkdir(parents=True)
        Path("unrelated/deep").mkdir(parents=True)
        Path("selected/nested/a.txt").write_text("chosen", encoding="utf-8")
        Path("unrelated/deep/b.txt").write_text("unrelated", encoding="utf-8")
        visited = []
        original = os.walk

        def walk(*args, **kwargs):
            for entry in original(*args, **kwargs):
                visited.append(Path(entry[0]).relative_to(self.root.resolve()).as_posix())
                yield entry

        with mock.patch("ledger.sources.os.walk", side_effect=walk):
            code, report = self.run_ingest("--only", "selected/nested/a.txt")
        self.assertEqual(code, 0)
        self.assertEqual([item["key"] for item in report["data"]["ingested"]], ["selected/nested/a.txt"])
        self.assertEqual(visited, [".", "selected", "selected/nested"])

    def test_duplicate_mounts_join_one_existing_task_without_refreshing_snapshot(self):
        from ledger import Wiki

        source = write_zip(self.root / "a.docx", word_parts())
        code, report = self.run_ingest()
        self.assertEqual(code, 0)
        task_id = report["data"]["queued_tasks"][0]
        wiki = Wiki(Path.cwd())
        wiki.ensure(push=False)
        original = json.loads(wiki.task_row(task_id)["inputs"])["sources"][0]
        wiki.close()
        for name in ("b.docx", "c.docx"):
            shutil.copyfile(source, self.root / name)
        original_lookup = Wiki.open_task_for_raw
        with mock.patch.object(Wiki, "open_task_for_raw", autospec=True, side_effect=original_lookup) as lookup:
            code, report = self.run_ingest()
        self.assertEqual(code, 0)
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(report["data"]["queued_tasks"], [])
        wiki = Wiki(Path.cwd())
        wiki.ensure(push=False)
        self.addCleanup(wiki.close)
        snapshots = {item["key"]: item for item in json.loads(wiki.task_row(task_id)["inputs"])["sources"]}
        self.assertEqual(set(snapshots), {"a.docx", "b.docx", "c.docx"})
        self.assertEqual(snapshots["a.docx"], original)

    def test_raw_body_change_expires_old_decisions_and_requeues_all_mounts(self):
        from ledger import Wiki

        for name in ("a.txt", "b.txt"):
            Path(name).write_text("A shared document.", encoding="utf-8")
        _, report = self.run_ingest()
        old_task = report["data"]["queued_tasks"][0]
        wiki = Wiki(Path.cwd())
        wiki.ensure(push=False)
        self.addCleanup(wiki.close)
        wiki.set_source_status("a.txt", "done")
        wiki.set_source_status("b.txt", "skipped")
        raw = Path(wiki.source_row("a.txt")["raw"])
        edited = raw.read_text(encoding="utf-8").replace("A shared document.", "A changed document.")
        raw.write_text(edited, encoding="utf-8")
        code, report = self.run_ingest("--only", "a.txt")
        self.assertEqual(code, 0)
        self.assertEqual(wiki.task_row(old_task)["state"], "expired")
        self.assertEqual(wiki.source_row("a.txt")["status"], "pending")
        self.assertEqual(wiki.source_row("b.txt")["status"], "pending")
        self.assertEqual(raw.read_text(encoding="utf-8"), edited)
        self.assertEqual(len(report["data"]["queued_tasks"]), 1)
        new_task = wiki.task_row(report["data"]["queued_tasks"][0])
        self.assertEqual({item["key"] for item in json.loads(new_task["inputs"])["sources"]},
                         {"a.txt", "b.txt"})
        code, report = self.run_ingest()
        self.assertEqual(code, 0)
        self.assertEqual(report["data"]["queued_tasks"], [])
        task = wiki.open_task_for_raw(wiki.source_row("a.txt")["raw_id"])
        sources = json.loads(wiki.task_row(task["id"])["inputs"])["sources"]
        self.assertEqual({item["key"] for item in sources}, {"a.txt", "b.txt"})

    def test_failed_source_retries_even_when_original_bytes_are_restored(self):
        from ledger import Wiki

        path = Path("source.txt")
        path.write_text("Original content.", encoding="utf-8")
        self.assertEqual(self.run_ingest()[0], 0)
        with mock.patch.object(cli_ingest, "extract_text", side_effect=ValueError("Transient parser error")):
            self.assertEqual(self.run_ingest("--force")[0], 1)
        wiki = Wiki(Path.cwd())
        wiki.ensure(push=False)
        self.addCleanup(wiki.close)
        self.assertEqual(wiki.source_row("source.txt")["status"], "failed")
        with mock.patch.object(cli_ingest, "extract_text", wraps=ingest.extract_text) as extract:
            code, report = self.run_ingest()
        self.assertEqual(code, 0)
        self.assertEqual(extract.call_count, 1)
        self.assertEqual(wiki.source_row("source.txt")["status"], "pending")

    def test_dry_run_does_not_change_failure_status_or_publish(self):
        from ledger import Wiki

        Path("source.txt").write_text("Original content.", encoding="utf-8")
        self.assertEqual(self.run_ingest()[0], 0)
        wiki = Wiki(Path.cwd())
        wiki.ensure(push=False)
        self.addCleanup(wiki.close)
        wiki.set_source_status("source.txt", "missing")
        before = {path.relative_to(self.root): path.read_bytes()
                  for path in self.root.rglob("*") if path.is_file()}
        code, report = self.run_ingest("--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(report["data"]["restored"], ["source.txt"])
        self.assertEqual(wiki.source_row("source.txt")["status"], "missing")
        after = {path.relative_to(self.root): path.read_bytes()
                 for path in self.root.rglob("*") if path.is_file()}
        self.assertEqual(before, after)

    def test_force_preserves_and_adopts_edited_raw_with_fresh_snapshot(self):
        from ledger import Wiki
        from ingest import raw_body_digest

        Path("source.txt").write_text("Original content.", encoding="utf-8")
        _, report = self.run_ingest()
        old_task = report["data"]["queued_tasks"][0]
        wiki = Wiki(Path.cwd())
        wiki.ensure(push=False)
        self.addCleanup(wiki.close)
        raw = Path(wiki.source_row("source.txt")["raw"])
        edited = raw.read_text(encoding="utf-8").replace("Original content.", "Edited content.")
        raw.write_text(edited, encoding="utf-8")
        code, report = self.run_ingest("--force")
        self.assertEqual(code, 0)
        self.assertEqual(raw.read_text(encoding="utf-8"), edited)
        self.assertEqual(wiki.source_row("source.txt")["raw_digest"], raw_body_digest(raw))
        self.assertEqual(wiki.task_row(old_task)["state"], "expired")
        task = wiki.task_row(report["data"]["queued_tasks"][0])
        self.assertIsNone(wiki.task_drift(task))


if __name__ == "__main__":
    unittest.main()

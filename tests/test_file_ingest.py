"""Incremental ingestion behavior in disposable workspaces."""
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/scripts'))
from manifest import load_manifest
from errors import WikiError


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / '资料.txt'
        self.source.write_text('批准流程：由负责人确认。', encoding='utf-8')

    def catalog(self):
        self.assertIsNotNone(importlib.util.find_spec('catalog'), 'file ingestion module required')
        return importlib.import_module('catalog')

    def raw(self):
        return self.root / load_manifest(self.root)['sources']['资料.txt']['raw']

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() if p.is_file() else None
                for p in self.root.rglob('*')}

    def test_text_extract_and_unchanged_does_not_parse(self):
        catalog = self.catalog()
        result = catalog.ingest_sources(self.root)
        self.assertEqual(result['ingested'], ['资料.txt'])
        self.assertIn('批准流程', self.raw().read_text())
        record = load_manifest(self.root)['sources']['资料.txt']
        self.assertEqual(record['parser'], 'text')
        self.assertEqual(record['status'], 'ready')
        with patch.object(catalog, 'extract_text', side_effect=AssertionError('unnecessary parse')):
            self.assertEqual(catalog.ingest_sources(self.root)['unchanged'], ['资料.txt'])

    def test_manifest_is_saved_periodically_not_per_source(self):
        catalog = self.catalog()
        for i in range(401):
            (self.root / f'doc-{i}.txt').write_text(f'第 {i} 份文档', encoding='utf-8')
        real_save = catalog.save_manifest
        calls = []

        def counted_save(root, manifest):
            calls.append(1)
            real_save(root, manifest)

        with patch.object(catalog, 'save_manifest', side_effect=counted_save):
            catalog.ingest_sources(self.root)
        # 200/400 各一次，循环结束后一次；不应每份都保存。
        self.assertLessEqual(len(calls), 3)

    def test_modified_or_missing_raw_rebuilt(self):
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        original = self.raw().read_bytes()
        self.raw().write_text('tampered')
        catalog.ingest_sources(self.root)
        self.assertEqual(self.raw().read_bytes(), original)
        self.raw().unlink()
        catalog.ingest_sources(self.root)
        self.assertEqual(self.raw().read_bytes(), original)

    def test_parse_failure_retains_old_raw(self):
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        original = self.raw().read_bytes()
        self.source.write_text('新的流程')
        with patch.object(catalog, 'extract_text', side_effect=ValueError('broken document')):
            result = catalog.ingest_sources(self.root)
        self.assertEqual(result['failed'], ['资料.txt'])
        self.assertEqual(self.raw().read_bytes(), original)
        self.assertEqual(load_manifest(self.root)['sources']['资料.txt']['status'], 'failed')

    def test_parser_wiki_error_is_a_per_source_failure(self):
        catalog = self.catalog()
        with patch.object(catalog, 'extract_text', side_effect=WikiError('E_PARSE', 'bad PDF')):
            result = catalog.ingest_sources(self.root)
        self.assertEqual(result['failed'], ['资料.txt'])
        self.assertEqual(load_manifest(self.root)['sources']['资料.txt']['status'], 'failed')

    def test_missing_source_retains_content(self):
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        original = self.raw().read_bytes()
        self.source.unlink()
        self.assertEqual(catalog.ingest_sources(self.root)['vanished'], ['资料.txt'])
        self.assertEqual(self.raw().read_bytes(), original)

    def test_only_does_not_mark_others_missing(self):
        catalog = self.catalog()
        other = self.root / 'other.txt'
        other.write_text('other')
        catalog.ingest_sources(self.root)
        other.unlink()
        catalog.ingest_sources(self.root, only=['资料.txt'])
        self.assertEqual(load_manifest(self.root)['sources']['other.txt']['status'], 'ready')

    def test_hidden_and_wiki_are_excluded(self):
        catalog = self.catalog()
        for directory in ['.hidden', 'wiki', 'nested/.cache']:
            folder = self.root / directory
            folder.mkdir(parents=True)
            (folder / 'skip.txt').write_text('skip')
        self.assertEqual(catalog.scan_sources(self.root, None), [self.source])
        self.assertEqual(catalog.scan_sources(self.root, ['wiki']), [])

    def test_dry_run_has_no_persistent_writes_or_installs(self):
        catalog = self.catalog()
        before = self.snapshot()
        with patch.object(catalog, 'extract_text', side_effect=AssertionError('dry run should only scan')):
            catalog.ingest_sources(self.root, dry_run=True)
        self.assertEqual(self.snapshot(), before)

    def test_only_dot_marks_missing_sources(self):
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        self.source.unlink()
        self.assertEqual(catalog.ingest_sources(self.root, only=['.'])['vanished'], ['资料.txt'])

    def test_truncation_stays_visible_on_unchanged_run(self):
        catalog = self.catalog()
        with patch.object(catalog, 'MAX_RAW_CHARS', 8):
            self.assertEqual(catalog.ingest_sources(self.root)['truncated'], ['资料.txt'])
            self.assertEqual(catalog.ingest_sources(self.root)['truncated'], ['资料.txt'])

    def test_oversize_keeps_previous_raw(self):
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        previous = self.raw().read_bytes()
        from manifest import save_manifest
        manifest = load_manifest(self.root)
        manifest['config']['ingest']['max_source_bytes'] = 1
        save_manifest(self.root, manifest)
        self.assertEqual(catalog.ingest_sources(self.root)['oversize'], ['资料.txt'])
        self.assertEqual(self.raw().read_bytes(), previous)

    def test_modern_office_ingests_without_dependencies(self):
        import zipfile
        fixtures = {
            'word.docx': {'word/document.xml': '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Office批准</w:t></w:r></w:p></w:body></w:document>'},
            'sheet.xlsx': {'xl/workbook.xml': '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="批准" sheetId="1" r:id="s"/></sheets></workbook>', 'xl/_rels/workbook.xml.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="s" Target="worksheets/sheet1.xml" Type="worksheet"/></Relationships>', 'xl/worksheets/sheet1.xml': '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Office批准</t></is></c></row></sheetData></worksheet>'},
        }
        for name, parts in fixtures.items():
            with zipfile.ZipFile(self.root / name, 'w') as archive:
                for member, text in parts.items():
                    archive.writestr(member, text)
        result = self.catalog().ingest_sources(self.root)
        self.assertEqual(result['dependencies'], [])
        self.assertTrue(set(fixtures) <= set(result['ingested']))
        for name in fixtures:
            record = load_manifest(self.root)['sources'][name]
            self.assertIn('Office批准', (self.root / record['raw']).read_text())

    def test_old_database_rejected(self):
        catalog = self.catalog()
        (self.root / '.wiki').mkdir()
        (self.root / '.wiki/wiki.db').write_text('old')
        with self.assertRaises(WikiError):
            catalog.ingest_sources(self.root)
        self.assertFalse((self.root / 'wiki').exists())


if __name__ == '__main__':
    unittest.main()

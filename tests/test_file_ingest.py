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

    def test_unscanned_missing_reports_deleted_outside_scope(self):
        """三态：本批确认存在 / 本批确认消失 / 本批未扫但已消失。"""
        catalog = self.catalog()
        inner = self.root / '资料'
        inner.mkdir()
        (inner / 'inner.txt').write_text('inner')
        catalog.ingest_sources(self.root)
        # 本批扫到且在：root.txt
        # 本批范围内被删：资料/inner.txt 由 --only . 判定为 vanished
        # 本批未扫但已消失：删掉 资料/ 后只扫 资料.txt
        (inner / 'inner.txt').unlink()
        result = catalog.ingest_sources(self.root, only=['资料.txt'])
        self.assertEqual(result['unchanged'], ['资料.txt'])
        self.assertEqual(result['vanished'], [])
        self.assertEqual(result['unscanned_missing'], ['资料/inner.txt'])
        # 未扫来源的清单状态不被新字段改写
        self.assertEqual(load_manifest(self.root)['sources']['资料/inner.txt']['status'], 'ready')

    def test_unscanned_missing_empty_when_nothing_outside_scope(self):
        """全库扫描时不存在「未扫但已消失」：删除一律走 vanished。"""
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        self.source.unlink()
        result = catalog.ingest_sources(self.root, only=['.'])
        self.assertEqual(result['vanished'], ['资料.txt'])
        self.assertEqual(result['unscanned_missing'], [])
        self.assertEqual(load_manifest(self.root)['unscanned_missing'], [])

    def test_unscanned_missing_persists_in_manifest_and_status(self):
        """返回值之外还要能被下一条 status 命令看见，否则等于当场有效。"""
        from coverage import compute_coverage
        catalog = self.catalog()
        inner = self.root / '资料'
        inner.mkdir()
        (inner / 'inner.txt').write_text('inner')
        catalog.ingest_sources(self.root)
        (inner / 'inner.txt').unlink()
        catalog.ingest_sources(self.root, only=['资料.txt'])
        manifest = load_manifest(self.root)
        self.assertEqual(manifest['unscanned_missing'], ['资料/inner.txt'])
        # status 单独一条命令就能看见，且与「已确认缺失」分开
        status = compute_coverage(self.root)
        self.assertEqual(status['unscanned_missing'], ['资料/inner.txt'])
        self.assertEqual(status['anomalies'], [])
        self.assertIn('W_UNSCANNED_MISSING', [warning['code'] for warning in status['warnings']])

    def test_unscanned_missing_clears_when_file_returns(self):
        """覆盖而非追加：文件回来了就必须从清单消失。"""
        from coverage import compute_coverage
        catalog = self.catalog()
        inner = self.root / '资料'
        inner.mkdir()
        (inner / 'inner.txt').write_text('inner')
        catalog.ingest_sources(self.root)
        (inner / 'inner.txt').unlink()
        catalog.ingest_sources(self.root, only=['资料.txt'])
        self.assertEqual(load_manifest(self.root)['unscanned_missing'], ['资料/inner.txt'])
        (inner / 'inner.txt').write_text('inner')
        catalog.ingest_sources(self.root, only=['资料.txt'])
        self.assertEqual(load_manifest(self.root)['unscanned_missing'], [])
        self.assertEqual(compute_coverage(self.root)['unscanned_missing'], [])

    def test_unscanned_missing_manifest_field_validated(self):
        """脏数据不能混进清单：非 list、未知 key、重复 key 都要拒绝。"""
        from manifest import validate_manifest
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        good = load_manifest(self.root)
        for bad in ('not-a-list', ['不存在的来源.txt'], ['资料.txt', '资料.txt']):
            broken = {**good, 'unscanned_missing': bad}
            broken['sources'] = dict(good['sources'])
            with self.assertRaises(WikiError):
                validate_manifest(broken)

    def test_unscanned_missing_requires_file_to_be_gone(self):
        """未扫但仍在的来源不进新字段：新字段只说实际判定结果，不猜。"""
        catalog = self.catalog()
        other = self.root / 'other.txt'
        other.write_text('other')
        catalog.ingest_sources(self.root)
        result = catalog.ingest_sources(self.root, only=['资料.txt'])
        self.assertEqual(result['unscanned_missing'], [])
        self.assertEqual(load_manifest(self.root)['sources']['other.txt']['status'], 'ready')

    def test_rename_keeps_old_raw_and_records_anomaly(self):
        """改名＝旧 key 缺失 + 新 key 新增：旧 raw 保留是有意设计。"""
        from coverage import compute_coverage
        catalog = self.catalog()
        catalog.ingest_sources(self.root)
        old_raw = self.raw()
        original = old_raw.read_bytes()
        self.source.rename(self.root / '方案.txt')
        result = catalog.ingest_sources(self.root)
        self.assertEqual(result['ingested'], ['方案.txt'])
        self.assertEqual(result['vanished'], ['资料.txt'])
        record = load_manifest(self.root)['sources']['资料.txt']
        self.assertEqual(record['status'], 'missing')
        self.assertEqual(record['error'], 'source is missing')
        self.assertEqual(old_raw.read_bytes(), original)
        anomalies = {item['key']: item for item in compute_coverage(self.root)['anomalies']}
        self.assertIn('资料.txt', anomalies)
        self.assertEqual(anomalies['资料.txt']['status'], 'missing')
        self.assertEqual(anomalies['资料.txt']['message'], 'source is missing')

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

"""Coverage is recomputed from current files, never queued work."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/scripts'))
from catalog import ingest_sources
from errors import WikiError
from manifest import load_manifest
from test_file_pages import write_page
import importlib


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / '资料.txt'
        self.source.write_text('批准流程：由负责人确认。')
        ingest_sources(self.root)

    def coverage(self):
        self.assertIsNotNone(importlib.util.find_spec('coverage'), 'coverage module required')
        module = importlib.import_module('coverage')
        self.assertTrue(hasattr(module, 'compute_coverage'), 'file coverage interface required')
        return module

    def test_pending_covered_and_skipped(self):
        module = self.coverage()
        self.assertEqual(module.compute_coverage(self.root)['pending_sources'], ['资料.txt'])
        path = write_page(self.root)
        self.assertTrue(module.compute_coverage(self.root)['complete'])
        path.unlink()
        digest = load_manifest(self.root)['sources']['资料.txt']['raw_digest']
        module.record_skip(self.root, '资料.txt', digest, '仅目录，无新增知识')
        status = module.compute_coverage(self.root)
        self.assertEqual(status['skipped'], ['资料.txt'])
        self.assertTrue(status['complete'])

    def test_raw_change_invalidates_page_and_skip(self):
        module = self.coverage()
        write_page(self.root)
        digest = load_manifest(self.root)['sources']['资料.txt']['raw_digest']
        module.record_skip(self.root, '资料.txt', digest, '无需整理')
        self.source.write_text('批准流程已变更，由经理批准。')
        ingest_sources(self.root)
        status = module.compute_coverage(self.root)
        self.assertEqual(status['pending_sources'], ['资料.txt'])
        self.assertEqual(status['stale_pages'], ['approval'])
        self.assertEqual(status['skipped'], [])
        self.assertFalse(status['complete'])

    def test_old_raw_with_missing_source_is_anomaly(self):
        module = self.coverage()
        write_page(self.root)
        self.source.unlink()
        ingest_sources(self.root)
        status = module.compute_coverage(self.root)
        self.assertTrue(status['anomalies'])
        self.assertFalse(status['complete'])

    def test_invalid_pages_do_not_prove_coverage(self):
        module = self.coverage()
        write_page(self.root, quote='编造内容')
        status = module.compute_coverage(self.root)
        self.assertEqual(status['pending_sources'], ['资料.txt'])
        self.assertFalse(status['complete'])

    def test_skip_only_completion_is_flagged(self):
        """complete stays mechanical, but zero pages must be visible as a warning."""
        module = self.coverage()
        digest = load_manifest(self.root)['sources']['资料.txt']['raw_digest']
        module.record_skip(self.root, '资料.txt', digest, '仅目录，无新增知识')
        status = module.compute_coverage(self.root)
        self.assertTrue(status['complete'])
        self.assertEqual(status['pages'], 0)
        self.assertEqual(status['covered'], [])
        self.assertEqual([w['code'] for w in status['warnings']], ['W_NO_PAGES'])

    def test_page_coverage_carries_no_warning(self):
        module = self.coverage()
        write_page(self.root)
        status = module.compute_coverage(self.root)
        self.assertTrue(status['complete'])
        self.assertEqual(status['pages'], 1)
        self.assertEqual(status['covered'], ['资料.txt'])
        self.assertEqual(status['warnings'], [])

    def test_skip_requires_current_ready_digest_and_reason(self):
        module = self.coverage()
        digest = load_manifest(self.root)['sources']['资料.txt']['raw_digest']
        for key, value, reason in [('unknown', digest, '无用'), ('资料.txt', 'old', '无用'), ('资料.txt', digest, ' ')]:
            with self.assertRaises(WikiError):
                module.record_skip(self.root, key, value, reason)

    def test_status_is_derived_without_writes(self):
        module = self.coverage()
        write_page(self.root)
        def snapshot():
            return {str(p.relative_to(self.root)): p.read_bytes() if p.is_file() else None for p in self.root.rglob('*')}
        before = snapshot()
        first = module.compute_coverage(self.root)
        self.assertEqual(module.compute_coverage(self.root), first)
        self.assertEqual(snapshot(), before)


if __name__ == '__main__':
    unittest.main()

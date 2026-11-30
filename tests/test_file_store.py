"""File store contracts: never overwrite invalid state or escape the workspace."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/zj-doc-wiki/scripts'))
from errors import WikiError
from workspace import inside_root
import util


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def store(self):
        self.assertIsNotNone(importlib.util.find_spec('manifest'), 'file manifest module is required')
        return importlib.import_module('manifest')

    def test_read_missing_has_no_writes(self):
        value = self.store().load_manifest(self.root)
        self.assertEqual(value['schema_version'], 1)
        self.assertEqual(value['sources'], {})
        self.assertEqual(value['dispositions'], {})
        self.assertFalse((self.root / '.wiki').exists())

    def test_manifest_roundtrip(self):
        store = self.store()
        value = store.load_manifest(self.root)
        value['dispositions']['资料.txt'] = {'raw_digest': 'abc', 'reason': '无新事实'}
        store.save_manifest(self.root, value)
        self.assertEqual(store.load_manifest(self.root), value)

    def test_invalid_manifest_is_not_overwritten(self):
        store = self.store()
        target = self.root / '.wiki/manifest.json'
        target.parent.mkdir()
        for bad in ('{', '{"schema_version": 99}', '{"schema_version": 1, "sources": []}'):
            target.write_text(bad)
            with self.assertRaises(WikiError):
                store.load_manifest(self.root)
            with self.assertRaises(WikiError):
                store.save_manifest(self.root, {'schema_version': 1, 'sources': {}, 'dispositions': {}})
            self.assertEqual(target.read_text(), bad)

    def test_key_paths_are_stable_and_distinct(self):
        store = self.store()
        keys = ['甲/方案 1.txt', '乙/方案 1.txt']
        paths = [store.source_raw_path(key) for key in keys]
        self.assertNotEqual(*paths)
        self.assertEqual(paths[0], store.source_raw_path(keys[0]))
        self.assertEqual(Path(paths[0]).parent.as_posix(), 'wiki/raw')
        with self.assertRaises(WikiError):
            store.source_raw_path('../secret')

    def test_external_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            (self.root / '.wiki').symlink_to(outside, target_is_directory=True)
            with self.assertRaises(WikiError):
                self.store().load_manifest(self.root)
        with self.assertRaises(WikiError):
            inside_root(self.root, '../outside', 'test', 'stay inside')

    def test_atomic_failure_preserves_previous_file(self):
        self.assertTrue(hasattr(util, 'atomic_write'), 'atomic_write interface is required')
        target = self.root / 'sample.txt'
        target.write_text('before')
        with patch.object(util.os, 'replace', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                util.atomic_write(target, 'after')
        self.assertEqual(target.read_text(), 'before')
        self.assertEqual([p.name for p in self.root.iterdir()], ['sample.txt'])

    def test_json_frontmatter_values_roundtrip(self):
        from frontmatter import split_frontmatter
        expected = {'sources': [{'key': '资料.txt', 'raw_digest': 'abc'}], 'boundaries': {'covered': ['流程'], 'not_covered': []}}
        text = '---\n' + '\n'.join(f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in expected.items()) + '\n---\n\nBody'
        self.assertEqual(split_frontmatter(text), (expected, 'Body'))

    def test_malformed_source_and_config_rejected(self):
        store = self.store()
        for field, value in [('max_source_bytes', 'large'), ('max_source_bytes', -1), ('auto_install_dependencies', 'yes')]:
            manifest = store.empty_manifest()
            manifest['config']['ingest'][field] = value
            with self.assertRaises(WikiError):
                store.save_manifest(self.root, manifest)
        manifest = store.empty_manifest()
        manifest['sources']['a.txt'] = {'raw': store.source_raw_path('a.txt')}
        with self.assertRaises(WikiError):
            store.save_manifest(self.root, manifest)

    def test_old_database_rejected(self):
        store = self.store()
        (self.root / '.wiki').mkdir()
        (self.root / '.wiki/wiki.db').write_bytes(b'old database')
        with self.assertRaises(WikiError):
            store.save_manifest(self.root, store.empty_manifest())
        self.assertFalse((self.root / '.wiki/manifest.json').exists())


if __name__ == '__main__':
    unittest.main()

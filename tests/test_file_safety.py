"""Regression probes from the independent file-first review."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/scripts'
sys.path.insert(0, str(SCRIPTS))
from catalog import ingest_sources
from errors import WikiError
from manifest import load_manifest


class SafetyTests(unittest.TestCase):
    def test_raw_symlink_cannot_overwrite_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / 'source.txt'
            source.write_text('original source')
            ingest_sources(root)
            raw = root / load_manifest(root)['sources']['source.txt']['raw']
            raw.unlink()
            raw.symlink_to(source)
            try:
                ingest_sources(root)
            except WikiError as error:
                self.assertEqual(error.code, 'E_PATH')
            self.assertEqual(source.read_text(), 'original source')

    def test_unreferenced_raw_tampering_is_detected(self):
        from validation import check_files
        from search import query_files
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / 'source.txt').write_text('original source')
            ingest_sources(root)
            raw = root / load_manifest(root)['sources']['source.txt']['raw']
            raw.write_text(raw.read_text().replace('original source', 'forged claim'))
            self.assertTrue(check_files(root)['errors'])
            result = query_files(root, ['forged'])
            self.assertTrue(result['diagnostics'])
            self.assertFalse(any(item['status'] == 'ready' for item in result['raw']))

    def test_manifest_symlink_does_not_overwrite_other_file(self):
        from manifest import save_manifest
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            manifest = load_manifest(root)
            target = root / 'backup.json'
            original = json.dumps(manifest)
            target.write_text(original)
            (root / '.wiki').mkdir()
            (root / '.wiki/manifest.json').symlink_to(target)
            manifest['config']['ingest']['max_source_bytes'] = 123
            with self.assertRaises(WikiError):
                save_manifest(root, manifest)
            self.assertEqual(target.read_text(), original)

    def test_bad_xlsx_shared_string_is_isolated(self):
        from documents import S, R
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with ZipFile(root / 'broken.xlsx', 'w') as archive:
                archive.writestr('xl/workbook.xml', f'<workbook xmlns="{S[1:-1]}" xmlns:r="{R[1:-1]}"><sheets><sheet name="Sheet" r:id="rId1"/></sheets></workbook>')
                archive.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="sheet"/></Relationships>')
                archive.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{S[1:-1]}"><sheetData><row><c r="A1" t="s"><v>999</v></c></row></sheetData></worksheet>')
            (root / 'good.txt').write_text('good source')
            result = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'wiki.py'), 'ingest', '--json'], cwd=root, text=True, capture_output=True)
            self.assertTrue(result.stdout, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['data']['failed'], ['broken.xlsx'])
            self.assertIn('good.txt', report['data']['ingested'])

    def test_malformed_office_is_per_source_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with ZipFile(root / 'broken.docx', 'w') as archive:
                archive.writestr('wrong.xml', '<broken/>')
            (root / 'good.txt').write_text('good source')
            result = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'wiki.py'), 'ingest', '--json'],
                                    cwd=root, text=True, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['data']['failed'], ['broken.docx'])
            self.assertIn('good.txt', report['data']['ingested'])


if __name__ == '__main__':
    unittest.main()

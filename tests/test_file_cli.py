"""Minimal command surface and isolated end-to-end use."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ENTRY = Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/scripts/wiki.py'


class CLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-B', str(ENTRY), *args], cwd=self.root, capture_output=True, text=True)

    def test_empty_status_and_query_do_not_initialize(self):
        for args in [('status',), ('context',), ('query', '批准'), ('workflow', 'list'), ('version',)]:
            result = self.run_cli(*args, '--json')
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertTrue(json.loads(result.stdout)['ok'])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_ingest_skip_status_end_to_end(self):
        (self.root / '资料.txt').write_text('负责人确认')
        result = self.run_cli('ingest', '--json')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        manifest = json.loads((self.root / '.wiki/manifest.json').read_text())
        digest = manifest['sources']['资料.txt']['raw_digest']
        result = self.run_cli('skip', '资料.txt', '--raw-digest', digest, '--reason', '无需整理', '--json')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        status = json.loads(self.run_cli('status', '--json').stdout)
        self.assertTrue(status['data']['complete'])
        self.assertFalse((self.root / '.wiki/wiki.db').exists())

    def test_direct_page_cycle_and_incremental_resume(self):
        source = self.root / '资料.txt'
        source.write_text('批准流程：由负责人确认。')
        self.assertEqual(self.run_cli('ingest', '--json').returncode, 0)
        manifest = json.loads((self.root / '.wiki/manifest.json').read_text())
        record = manifest['sources']['资料.txt']
        template = ENTRY.parents[1] / 'templates/concept.md'
        text = template.read_text().replace('SOURCE_KEY', '资料.txt').replace('RAW_DIGEST', record['raw_digest']).replace('RAW_FILENAME', Path(record['raw']).name)
        page = self.root / 'wiki/pages/concept.md'
        page.parent.mkdir(parents=True)
        page.write_text(text)
        self.assertEqual(self.run_cli('check', '--json').returncode, 0)
        self.assertTrue(json.loads(self.run_cli('status', '--json').stdout)['data']['complete'])
        page.write_text(page.read_text().replace('## 要点', '用户补充说明。\n\n## 要点'))
        self.assertTrue(json.loads(self.run_cli('query', '用户补充说明', '--json').stdout)['data']['pages'])
        source.write_text('批准流程：由负责人确认。新增规定。')
        self.assertEqual(self.run_cli('ingest', '--json').returncode, 0)
        status = json.loads(self.run_cli('status', '--json').stdout)['data']
        self.assertFalse(status['complete'])
        self.assertTrue(status['stale_pages'])
        self.assertIn('用户补充说明', page.read_text())
        old_digest = record['raw_digest']
        record = json.loads((self.root / '.wiki/manifest.json').read_text())['sources']['资料.txt']
        page.write_text(page.read_text().replace(old_digest, record['raw_digest']))
        self.assertTrue(json.loads(self.run_cli('status', '--json').stdout)['data']['complete'])

    def test_context_envelope_and_incremental_cycle(self):
        source = self.root / '资料.txt'
        source.write_text('批准流程：由负责人确认。')
        self.assertEqual(self.run_cli('ingest').returncode, 0)
        manifest = self.root / '.wiki/manifest.json'
        old = json.loads(manifest.read_text())['sources']['资料.txt']
        page = self.root / 'wiki/pages/concept.md'
        page.parent.mkdir(parents=True)
        template = (ENTRY.parents[1] / 'templates/concept.md').read_text()
        page.write_text(template.replace('SOURCE_KEY', '资料.txt').replace('RAW_DIGEST', old['raw_digest'])
                        .replace('RAW_FILENAME', Path(old['raw']).name))
        source.write_text('批准流程：由负责人确认。新增规定。')
        self.assertEqual(self.run_cli('ingest').returncode, 0)
        current = json.loads(manifest.read_text())['sources']['资料.txt']
        result = self.run_cli('context', '--json', '--root', '.')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        envelope = json.loads(result.stdout)
        self.assertEqual((envelope['command'], envelope['ok'], envelope['error']), ('context', True, None))
        data = envelope['data']
        self.assertFalse(data['status']['complete'])
        [target] = data['sources']
        self.assertEqual((target['key'], target['raw_digest']), ('资料.txt', current['raw_digest']))
        self.assertNotEqual(target['raw_digest'], old['raw_digest'])
        self.assertEqual(target['referenced_pages'], [{'id': data['pages'][0]['id'], 'path': 'wiki/pages/concept.md'}])
        self.assertEqual(set(data['pages'][0]['boundaries']), {'covered', 'not_covered'})

    def test_context_anomalies_are_data_not_completion(self):
        source = self.root / 'gone.txt'
        source.write_text('待消失的来源')
        self.assertEqual(self.run_cli('ingest').returncode, 0)
        source.unlink()
        self.assertEqual(self.run_cli('ingest').returncode, 1)
        result = self.run_cli('context')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        envelope = json.loads(result.stdout)
        self.assertTrue(envelope['ok'])
        self.assertFalse(envelope['data']['status']['complete'])
        self.assertEqual(envelope['data']['status']['anomalies'][0]['key'], 'gone.txt')
        self.assertEqual(envelope['data']['sources'][0]['status'], 'missing')
        result = self.run_cli('context', '--unknown')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['error']['code'], 'E_USAGE')

    def test_old_commands_and_flags_are_rejected(self):
        for args in [('next',), ('init',), ('sync',), ('submit', 'x'), ('query', '--task', 'x')]:
            result = self.run_cli(*args, '--json')
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertFalse(json.loads(result.stdout)['ok'])

    def test_root_escape_is_rejected(self):
        for command in ('status', 'context'):
            result = self.run_cli(command, '--root', '..', '--json')
            self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
            self.assertEqual(json.loads(result.stdout)['error']['code'], 'E_PATH')

    def test_content_errors_exit_one_and_arguments_two(self):
        path = self.root / 'wiki/pages/bad.md'
        path.parent.mkdir(parents=True)
        path.write_text('bad')
        result = self.run_cli('check', '--json')
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertFalse(json.loads(result.stdout)['ok'])
        result = self.run_cli('query', '--limit', 'oops', '--json')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['error']['code'], 'E_USAGE')


if __name__ == '__main__':
    unittest.main()

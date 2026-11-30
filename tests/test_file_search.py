"""Read-only direct-file search and companion discovery."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/zj-doc-wiki/scripts'))
import search
import workflows
from catalog import ingest_sources
from errors import WikiError
from test_file_pages import write_page

FLOW = '---\nname: 查询批准\ndescription: 批准查询\n---\n## 适用\n批准\n## 步骤\n- tool: query 批准\n- human: 确认\n- agent: 整理\n- verify: 检查\n'


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / '资料.txt').write_text('批准流程：由负责人确认。')
        ingest_sources(self.root)

    def query(self, *terms, **kwargs):
        self.assertTrue(hasattr(search, 'query_files'), 'direct file query required')
        return search.query_files(self.root, list(terms), **kwargs)

    def flow(self, relative):
        path = self.root / relative / 'WORKFLOW.md'
        path.parent.mkdir(parents=True)
        path.write_text(FLOW)

    def test_page_edit_immediately_searchable(self):
        page = write_page(self.root)
        page.write_text(page.read_text().replace('批准流程', '特别批准'))
        self.assertEqual(self.query('特别')['pages'][0]['title'], '特别批准')

    def test_page_id_lookup_and_raw_fallback(self):
        self.assertTrue(self.query('负责人')['raw'])
        write_page(self.root)
        self.assertEqual(self.query(page_id='approval')['pages'][0]['id'], 'approval')

    def test_bad_page_does_not_hide_valid_hits(self):
        write_page(self.root)
        (self.root / 'wiki/pages/bad.md').write_bytes(b'\xff')
        result = self.query('批准')
        self.assertTrue(result['pages'])
        self.assertTrue(result['diagnostics'])

    def test_stale_and_failed_sources_visible(self):
        write_page(self.root)
        (self.root / '资料.txt').unlink()
        ingest_sources(self.root)
        result = self.query('批准')
        self.assertEqual(result['pages'][0]['status'], 'stale')
        self.assertEqual(result['raw'][0]['status'], 'missing')

    def test_workflow_project_over_builtin(self):
        self.flow('wiki/workflows/topic-exploration')
        result = workflows.load(self.root, 'topic-exploration')
        self.assertEqual(result['workflow']['source'], 'project')
        self.assertEqual(result['path'], 'wiki/workflows/topic-exploration/WORKFLOW.md')

    def test_empty_workspace_can_load_builtin(self):
        with tempfile.TemporaryDirectory() as temp:
            result = workflows.load(Path(temp), 'topic-exploration')
            self.assertEqual(result['workflow']['source'], 'builtin')

    def test_legacy_root_is_not_loaded(self):
        self.flow('workflows/legacy')
        (self.root / 'topics').mkdir()
        (self.root / 'topics/old.md').write_text('批准')
        self.assertNotIn('legacy', [x['id'] for x in workflows.scan(self.root)])
        self.assertEqual(self.query('批准')['topics'], [])

    def test_topics_and_typed_workflow_contracts_preserved(self):
        self.flow('wiki/workflows/approval')
        path = self.root / 'wiki/topics/批准.md'
        path.parent.mkdir()
        path.write_text('# 批准探索\n\n批准依据\n## 依据\n- 页面：`approval`\n')
        result = self.query('批准')
        self.assertTrue(result['topics'])
        flow = workflows.load(self.root, 'approval')
        for field in ['tools', 'human_steps', 'agent_steps', 'verify_steps']:
            self.assertEqual(len(flow[field]), 1)

    def test_invalid_steps_are_discoverable_for_repair_but_not_usable(self):
        workflow_id = 'topic-exploration'
        self.flow(f'wiki/workflows/{workflow_id}')
        main = f'wiki/workflows/{workflow_id}/WORKFLOW.md'
        path = self.root / main
        header = FLOW.split('## 步骤')[0]
        for section, diagnostic in (
            ('', 'missing'),
            ('## 步骤\n这里没有列表', 'no list items'),
            ('## 步骤\n- 查询批准', 'not typed'),
            ('## 步骤\n- tool: query 批准\n- 整理', 'not typed'),
            ('## 步骤\n- tool:', 'no content'),
            ('## 步骤\n- human: 确认', 'no tool:'),
            ('## 步骤\n- tool: query 批准\n-', 'not typed'),
            ('## 步骤\n1. tool: query 批准\n2.', 'not typed'),
            ('~~~~md\n```\n## 步骤\n- tool: query 批准\n~~~~', 'missing'),
            ('~~~~md\n~~~\n## 步骤\n- tool: query 批准\n~~~~', 'missing'),
            ('<!--\n## 步骤\n- tool: query 批准\n-->', 'missing'),
        ):
            with self.subTest(section=section):
                path.write_text(header + section, encoding='utf-8')
                entries = [x for x in workflows.inventory(self.root)['workflows'] if x['id'] == workflow_id]
                self.assertEqual(len(entries), 1)
                entry = entries[0]
                self.assertFalse(entry['valid'])
                self.assertIn(diagnostic, entry['error'])
                self.assertTrue(entry['hint'])
                self.assertEqual(entry['main'], main)
                self.assertEqual((self.root / entry['main']).read_text(encoding='utf-8'), header + section)
                self.assertNotIn(workflow_id, [x['id'] for x in workflows.match(self.root, ['批准', '探索'], 20)])
                with self.assertRaises(WikiError) as failure:
                    workflows.load(self.root, workflow_id)
                self.assertEqual(failure.exception.code, 'E_WORKFLOW_INVALID')

        path.write_text(header + '## 步骤\n- tool: query 批准\n<!--\n- old prose\n## 旧标题\n-->\n- verify: 确认\n', encoding='utf-8')
        self.assertEqual(len(workflows.load(self.root, workflow_id)['verify_steps']), 1)
        self.assertIn(workflow_id, [x['id'] for x in workflows.match(self.root, ['批准'], 20)])
        self.assertEqual(workflows.load(self.root, workflow_id)['tools'][0]['text'], 'query 批准')

    def test_queries_are_read_only(self):
        write_page(self.root)
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.query('批准')
        workflows.inventory(self.root)
        self.assertEqual({str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)


if __name__ == '__main__':
    unittest.main()

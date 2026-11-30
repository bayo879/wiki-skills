"""Read-only curation navigation from source and page files."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_file_pages import write_page
from catalog import ingest_sources
from coverage import compute_coverage, record_skip
from manifest import load_manifest


def set_page_sources(page, sources):
    lines = page.read_text().splitlines(keepends=True)
    index = next(i for i, line in enumerate(lines) if line.startswith('sources: '))
    lines[index] = 'sources: ' + json.dumps(sources, ensure_ascii=False) + '\n'
    page.write_text(''.join(lines))


def snapshot(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob('*')}


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def prepare_page(self):
        (self.root / '资料.txt').write_text('批准流程：由负责人确认。')
        ingest_sources(self.root)
        return write_page(self.root)

    def ref(self, key):
        return {'key': key, 'raw_digest': load_manifest(self.root)['sources'][key]['raw_digest']}

    def test_pending_new_source_has_catalog_without_bodies(self):
        from context import build_context
        self.prepare_page()
        (self.root / '新材料.txt').write_text('独有而不应返回的原文字串')
        ingest_sources(self.root)
        data = build_context(self.root)
        record = load_manifest(self.root)['sources']['新材料.txt']
        self.assertEqual(data['sources'], [dict(key='新材料.txt', raw=record['raw'],
                                               raw_digest=record['raw_digest'], status='ready',
                                               error='', referenced_pages=[])])
        self.assertEqual(data['pages'], [dict(id='approval', title='批准流程', summary='由负责人确认。',
                                              boundaries={'covered': ['批准'], 'not_covered': ['执行']},
                                              path='wiki/pages/page.md')])
        self.assertNotIn('独有而不应返回的原文字串', str(data))

    def test_changed_source_matches_old_digest_and_skip(self):
        from context import build_context
        page = self.prepare_page()
        key, other = '资料.txt', '共同来源.txt'
        old_ref = self.ref(key)
        record_skip(self.root, key, old_ref['raw_digest'], '旧指纹')
        (self.root / other).write_text('共同来源证据')
        ingest_sources(self.root)
        other_ref = self.ref(other)
        set_page_sources(page, [old_ref, other_ref])
        other_record = load_manifest(self.root)['sources'][other]
        evidence = f'\n- [{other}](../raw/{Path(other_record["raw"]).name})：共同来源证据\n'
        page.write_text(page.read_text() + evidence)
        independent = write_page(self.root, name='other.md', page_id='other')
        set_page_sources(independent, [other_ref])
        independent.write_text(independent.read_text().split('## 依据')[0] + '## 依据\n' + evidence)
        (self.root / key).write_text('批准流程：由负责人确认。新增规定。')
        ingest_sources(self.root)
        digest = self.ref(key)['raw_digest']
        for skipped in ([], [key]):
            if skipped:
                record_skip(self.root, key, digest, '当前指纹')
            data = build_context(self.root)
            self.assertEqual(data['status']['skipped'], skipped)
            self.assertEqual(data['status']['stale_pages'], ['approval'])
            self.assertEqual([s['key'] for s in data['sources']], [key])
            self.assertEqual(data['sources'][0]['raw_digest'], digest)
            self.assertEqual(data['sources'][0]['referenced_pages'],
                             [{'id': 'approval', 'path': 'wiki/pages/page.md'}])

        # If the stale page is the only coverage, preserve status's pending co-source.
        independent.unlink()
        data = build_context(self.root)
        self.assertEqual(data['status']['pending_sources'], [other])
        self.assertEqual([s['key'] for s in data['sources']], sorted([key, other]))

    def test_diagnostics_and_anomalies_are_not_hidden(self):
        from context import build_context
        page = self.prepare_page()
        duplicate = write_page(self.root, name='duplicate.md')
        bad = page.with_name('bad.md')
        bad.write_bytes(b'\xff')
        page.with_name('no-meta.md').write_text('无元数据')
        set_page_sources(duplicate, [self.ref('资料.txt'), {'key': 'unknown', 'raw_digest': 'old'}, 'invalid'])
        for key in ('missing.txt', 'truncated.txt'):
            (self.root / key).write_text('这份文件较长')
        with patch('catalog.MAX_RAW_CHARS', 2):
            ingest_sources(self.root)
        (self.root / 'missing.txt').unlink()
        (self.root / 'failed.docx').write_bytes(b'not a zip')
        ingest_sources(self.root)
        raw = load_manifest(self.root)['sources']['资料.txt']['raw']
        (self.root / raw).write_text('被手改的原文')
        data = build_context(self.root)
        self.assertEqual(data['status'], compute_coverage(self.root))
        self.assertFalse(data['status']['complete'])
        self.assertEqual([(d['code'], d['path']) for d in data['diagnostics']], [('E_READ', 'wiki/pages/bad.md')])
        self.assertTrue({'E_ID', 'E_META', 'E_RAW', 'E_READ'} <= {e['code'] for e in data['status']['checks']['errors']})
        catalog = {row['path']: row for row in data['pages']}
        self.assertIsNone(catalog['wiki/pages/no-meta.md']['boundaries'])
        self.assertEqual(catalog['wiki/pages/duplicate.md']['id'], catalog['wiki/pages/page.md']['id'])
        sources = {s['key']: s for s in data['sources']}
        self.assertEqual(list(sources), ['failed.docx', 'missing.txt', 'truncated.txt', 'unknown', '资料.txt'])
        self.assertEqual(sources['failed.docx']['status'], 'failed')
        self.assertEqual(sources['missing.txt']['status'], 'missing')
        self.assertEqual(sources['truncated.txt']['error'], 'truncated')
        self.assertTrue(sources['资料.txt']['error'])
        self.assertEqual(sources['资料.txt']['referenced_pages'],
                         [{'id': 'approval', 'path': 'wiki/pages/duplicate.md'},
                          {'id': 'approval', 'path': 'wiki/pages/page.md'}])
        unknown = sources['unknown']
        self.assertEqual([unknown[k] for k in ('raw', 'raw_digest', 'status')], [None] * 3)
        self.assertTrue(unknown['error'])
        self.assertEqual(unknown['referenced_pages'], [{'id': 'approval', 'path': 'wiki/pages/duplicate.md'}])

    def test_stale_pages_with_malformed_ids_keep_diagnostics(self):
        from context import build_context
        self.prepare_page()
        malformed = write_page(self.root, name='malformed.md', page_id=['malformed'])
        (self.root / '资料.txt').write_text('批准流程：由负责人确认。新增规定。')
        ingest_sources(self.root)

        data = build_context(self.root)
        self.assertEqual(data['status']['stale_pages'], ['approval', 'wiki/pages/malformed.md'])
        self.assertTrue(any(e['code'] == 'E_META' and e['path'] == 'wiki/pages/malformed.md'
                            for e in data['status']['checks']['errors']))
        self.assertEqual([ref['path'] for ref in data['sources'][0]['referenced_pages']],
                         ['wiki/pages/malformed.md', 'wiki/pages/page.md'])

    def test_new_and_updated_sources_share_merge_flow(self):
        page = self.prepare_page()
        topic = page.read_text().replace('## 要点', '用户补充：保存审批记录。\n\n## 要点')
        page.write_text(topic)
        other = write_page(self.root, name='other.md', page_id='unrelated')
        (self.root / '归档.txt').write_text('归档材料保留一年。')
        ingest_sources(self.root)
        set_page_sources(other, [self.ref('归档.txt')])
        records = load_manifest(self.root)['sources']
        other.write_text(other.read_text().split('## 依据')[0].replace('批准流程', '归档规则')
                         + f'## 依据\n\n- [归档.txt](../raw/{Path(records["归档.txt"]["raw"]).name})：归档材料保留一年。\n')
        untouched = other.read_bytes()
        (self.root / '资料.txt').write_text('批准流程：由部门主管签字。')
        (self.root / '补充.txt').write_text('批准流程：签字后两个工作日内通知申请人。')
        ingest_sources(self.root)
        from context import build_context
        data = build_context(self.root)
        new, updated = data['sources']
        self.assertEqual((new['key'], updated['key']), ('补充.txt', '资料.txt'))
        self.assertEqual(new['referenced_pages'], [])
        self.assertEqual(updated['referenced_pages'], [{'id': 'approval', 'path': 'wiki/pages/page.md'}])
        self.assertIn('批准流程', [entry['title'] for entry in data['pages']])
        page.write_text(topic.replace('负责人确认', '部门主管签字')
                        .replace('## 依据', '- 签字后两个工作日内通知申请人。\n\n## 依据')
                        + f'- [补充.txt](../raw/{Path(new["raw"]).name})：签字后两个工作日内通知申请人。\n')
        set_page_sources(page, [self.ref('资料.txt'), self.ref('补充.txt')])
        self.assertIn('用户补充：保存审批记录。', page.read_text())
        self.assertNotIn('由负责人确认', page.read_text())
        self.assertEqual(other.read_bytes(), untouched)
        status = compute_coverage(self.root)
        self.assertEqual(status['checks']['errors'], [])
        self.assertTrue(status['complete'])

    def test_context_is_read_only_and_deterministic(self):
        from context import build_context
        self.assertEqual(build_context(self.root)['pages'], [])
        self.assertEqual(list(self.root.iterdir()), [])
        page = self.prepare_page()
        for broken in (False, True):
            if broken:
                page.write_bytes(b'\xff')
            before = snapshot(self.root)
            self.assertEqual(build_context(self.root), build_context(self.root))
            self.assertEqual(snapshot(self.root), before)

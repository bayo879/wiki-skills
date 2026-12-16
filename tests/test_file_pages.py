"""Direct Markdown page and evidence contracts."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/scripts'))
import pages
import validation
from catalog import ingest_sources
from manifest import load_manifest


def write_page(root, *, name='page.md', page_id='approval', quote='负责人确认', source='资料.txt', links=None, kind='concept'):
    record = load_manifest(root)['sources']['资料.txt']
    meta = dict(id=page_id, title='批准流程', type=kind, summary='由负责人确认。',
                boundaries={'covered': ['批准'], 'not_covered': ['执行']},
                sources=[{'key': source, 'raw_digest': record['raw_digest']}], links=links or [])
    sections = {'concept': ['要点'], 'entity': ['关键信息'], 'process': ['步骤', '注意事项']}[kind]
    body = '# 批准流程\n\n## 结论\n\n由负责人确认。\n\n' + '\n\n'.join('## ' + s + '\n\n- 由负责人确认。' for s in sections)
    body += f'\n\n## 依据\n\n- [{source}](../raw/{Path(record["raw"]).name})：{quote}\n'
    path = root / 'wiki/pages' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('---\n' + '\n'.join(f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in meta.items()) + '\n---\n\n' + body)
    return path


class PageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / '资料.txt').write_text('批准流程：由负责人确认。云网平台承载云网业务。')
        ingest_sources(self.root)

    def check(self):
        self.assertTrue(hasattr(validation, 'check_files'), 'read-only checks required')
        return validation.check_files(self.root)

    def test_direct_edit_and_rename_preserve_id(self):
        self.assertTrue(hasattr(pages, 'read_pages'), 'direct page reader required')
        path = write_page(self.root)
        moved = path.with_name('renamed.md')
        path.rename(moved)
        moved.write_text(moved.read_text().replace('批准流程', '新批准流程'))
        records, diagnostics = pages.read_pages(self.root)
        self.assertEqual(diagnostics, [])
        self.assertEqual(records[0]['meta']['id'], 'approval')
        self.assertEqual(records[0]['meta']['title'], '新批准流程')
        self.assertEqual(records[0]['path'], 'wiki/pages/renamed.md')

    def test_three_page_types_validate(self):
        for kind in ['concept', 'entity', 'process']:
            write_page(self.root, name=f'{kind}.md', page_id=kind, kind=kind)
        self.assertEqual(self.check()['errors'], [])

    def test_three_page_templates_validate(self):
        templates = Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/templates'
        record = load_manifest(self.root)['sources']['资料.txt']
        for kind in ['concept', 'entity', 'process']:
            text = (templates / f'{kind}.md').read_text().replace('SOURCE_KEY', '资料.txt').replace('RAW_DIGEST', record['raw_digest']).replace('RAW_FILENAME', Path(record['raw']).name)
            target = self.root / f'wiki/pages/{kind}.md'
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        self.assertEqual(self.check()['errors'], [])

    def test_bracketed_source_key_evidence(self):
        original = self.root / '资料.txt'
        original.rename(self.root / '报告[最终].txt')
        ingest_sources(self.root)
        record = load_manifest(self.root)['sources']['报告[最终].txt']
        template = Path(__file__).resolve().parents[1] / 'skills/zj-llm-wiki/templates/concept.md'
        text = template.read_text().replace('SOURCE_KEY', '报告[最终].txt').replace('RAW_DIGEST', record['raw_digest']).replace('RAW_FILENAME', Path(record['raw']).name)
        target = self.root / 'wiki/pages/brackets.md'
        target.parent.mkdir(parents=True)
        target.write_text(text)
        self.assertEqual(self.check()['errors'], [])
        target.write_text(text.replace('[报告[最终].txt]', r'[报告\[最终\].txt]'))
        self.assertEqual(self.check()['errors'], [])

    def test_quote_whitespace_normalization(self):
        write_page(self.root, quote='负责 人\t确认')
        self.assertEqual(self.check()['errors'], [])

    def page_with_evidence(self, evidence):
        record = load_manifest(self.root)['sources']['资料.txt']
        meta = dict(id='approval', title='批准流程', type='concept', summary='由负责人确认。',
                    boundaries={'covered': ['批准'], 'not_covered': ['执行']},
                    sources=[{'key': '资料.txt', 'raw_digest': record['raw_digest']}], links=[])
        body = ('# 批准流程\n\n## 结论\n\n由负责人确认。\n\n## 要点\n\n- 由负责人确认。\n\n'
                f'## 依据\n\n{evidence}\n')
        path = self.root / 'wiki/pages/evidence.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('---\n' + '\n'.join(f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in meta.items())
                        + '\n---\n\n' + body)
        return path

    def test_multiline_quote_uses_indented_continuation(self):
        (self.root / '资料.txt').write_text('批准流程说明：\n\n- 由负责人确认，\n- 由经办人复核。\n')
        ingest_sources(self.root)
        raw = Path(load_manifest(self.root)['sources']['资料.txt']['raw']).name
        self.page_with_evidence(
            f'- [资料.txt](../raw/{raw})：批准流程说明：\n  - 由负责人确认，\n  - 由经办人复核。')
        self.assertEqual(self.check()['errors'], [])

    def test_prose_in_evidence_section_is_ignored(self):
        record = load_manifest(self.root)['sources']['资料.txt']
        raw = Path(record['raw']).name
        self.page_with_evidence(
            f'下面只引用能支撑结论的一句，其余在正文里展开。\n\n'
            f'- [资料.txt](../raw/{raw})：由负责人确认。\n\n'
            f'---\n\n补充说明：本页只覆盖批准环节。')
        result = self.check()
        self.assertEqual(result['errors'], [])

    def test_evidence_still_requires_current_quote(self):
        raw = Path(load_manifest(self.root)['sources']['资料.txt']['raw']).name
        self.page_with_evidence(f'- [资料.txt](../raw/{raw})：被改写的引文\n  第二行')
        self.assertIn('E_QUOTE', {e['code'] for e in self.check()['errors']})

    def test_bad_quote_and_wrong_source_key(self):
        write_page(self.root, quote='不在原文')
        self.assertIn('E_QUOTE', {e['code'] for e in self.check()['errors']})
        write_page(self.root, source='wrong.txt')
        self.assertIn('E_SOURCE', {e['code'] for e in self.check()['errors']})

    def test_broken_raw_or_page_link(self):
        write_page(self.root, links=['absent'])
        self.assertIn('E_LINK', {e['code'] for e in self.check()['errors']})
        raw = load_manifest(self.root)['sources']['资料.txt']['raw']
        (self.root / raw).unlink()
        self.assertIn('E_RAW', {e['code'] for e in self.check()['errors']})

    def test_duplicate_id_and_bad_frontmatter(self):
        write_page(self.root)
        write_page(self.root, name='duplicate.md')
        self.assertIn('E_ID', {e['code'] for e in self.check()['errors']})
        (self.root / 'wiki/pages/bad.md').write_text('---\nid: bad\n---\nbody')
        result = self.check()
        self.assertIn('E_META', {e['code'] for e in result['errors']})
        self.assertTrue(all({'path', 'code', 'message'} <= e.keys() for e in result['errors']))

    def test_check_writes_nothing(self):
        write_page(self.root)
        def snapshot():
            return {str(p.relative_to(self.root)): p.read_bytes() if p.is_file() else None for p in self.root.rglob('*')}
        before = snapshot()
        self.check()
        self.assertEqual(snapshot(), before)


if __name__ == '__main__':
    unittest.main()

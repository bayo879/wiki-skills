"""Distribution must not retain a second, task-driven runtime."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/zj-doc-wiki/scripts'


class DistributionTests(unittest.TestCase):
    def test_skill_navigation_and_description(self):
        import re
        skill = ROOT / 'skills/zj-doc-wiki'
        homepage = (skill / 'SKILL.md').read_text()
        description = re.search(r'^description: (.+)$', homepage, re.M)
        self.assertIsNotNone(description)
        self.assertLessEqual(len(description.group(1)), 1024)
        self.assertNotIn('```', homepage)
        self.assertTrue((skill / 'references/operations.md').exists())
        for path in skill.rglob('*.md'):
            text = path.read_text()
            self.assertLess(len(text), 12000, str(path))
            self.assertLess(len(text.splitlines()), 1000, str(path))
            if 'templates' in path.parts:
                continue
            text = re.sub(r'```.*?```', '', text, flags=re.S)
            for match in re.finditer(r'\]\(([^)]+)\)', text):
                target = match.group(1).strip('<>').split('#')[0]
                if not target or '://' in target or '<' in target:
                    continue
                self.assertTrue((path.parent / target).exists(), f'{path}: {target}')

    def test_distribution_has_no_legacy_runtime(self):
        for name in ['ledger', 'task', 'tasks.py', 'view.py', 'view_naming.py', 'page_render.py', 'health.py']:
            self.assertFalse((SCRIPTS / name).exists(), name)
        for path in SCRIPTS.rglob('*.py'):
            self.assertNotIn('import sqlite3', path.read_text())
            self.assertNotIn('from ledger', path.read_text())
            self.assertNotIn('from task', path.read_text())
        self.assertEqual(sorted(p.name for p in (SCRIPTS / 'cli').glob('*.py')), ['__init__.py'])


if __name__ == '__main__':
    unittest.main()

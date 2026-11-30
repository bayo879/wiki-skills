"""Read each manifest and scan pages once within a read-only command."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/zj-doc-wiki/scripts'))
import manifest
import pages
from context import build_context
from coverage import compute_coverage
from search import query_files


class ReadReuseTests(unittest.TestCase):
    def test_commands_share_real_file_reads(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            for populated in (False, True):
                if populated:
                    directory = root / 'wiki/pages'
                    directory.mkdir(parents=True)
                    (directory / 'bad.md').write_bytes(b'\xff')
                    (directory / 'readable.md').write_text('批准', encoding='utf-8')
                for command, diagnostics in (
                    (build_context, lambda data: data['status']['checks']['errors']),
                    (compute_coverage, lambda data: data['checks']['errors']),
                    (lambda root: query_files(root, ['批准']), lambda data: data['diagnostics']),
                ):
                    with self.subTest(command=command, populated=populated):
                        with (
                            patch.object(manifest, 'manifest_path', wraps=manifest.manifest_path) as manifest_path,
                            patch.object(pages, 'markdown_files', wraps=pages.markdown_files) as scan,
                        ):
                            data = command(root)
                        self.assertEqual([entry['code'] for entry in diagnostics(data)].count('E_READ'), int(populated))
                        self.assertEqual(manifest_path.call_count, 1)
                        self.assertEqual(sum(call.args[1] == 'wiki/pages' for call in scan.call_args_list), 1)
                        if populated and command is build_context:
                            self.assertEqual([entry['code'] for entry in data['diagnostics']], ['E_READ'])

#!/usr/bin/env python3
"""Run file-first contracts and pure parser suites in disposable workspaces."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if any(arg != '--json' for arg in argv):
        print('usage: selftest.py [--json]', file=sys.stderr)
        return 2
    results = []
    for directory, pattern in [('tests', 'test_file_*.py'), ('skills/zj-doc-wiki/tests', 'test_ingest.py'), ('skills/zj-doc-wiki/tests', 'test_dependencies.py')]:
        result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', directory, '-p', pattern, '-q'], cwd=ROOT, capture_output=True, text=True)
        results.append({'suite': pattern, 'ok': result.returncode == 0, 'output': result.stdout + result.stderr})
    ok = all(item['ok'] for item in results)
    if '--json' in argv:
        print(json.dumps({'ok': ok, 'results': results}, ensure_ascii=False))
    else:
        for item in results:
            print(('PASS ' if item['ok'] else 'FAIL ') + item['suite'])
            print(item['output'], end='')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

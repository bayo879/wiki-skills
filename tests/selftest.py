#!/usr/bin/env python3
"""Run file-first contract tests in disposable workspaces."""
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
    pattern = 'test_file_*.py'
    result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', pattern, '-q'], cwd=ROOT, capture_output=True, text=True)
    ok = result.returncode == 0
    output = result.stdout + result.stderr
    if '--json' in argv:
        print(json.dumps({'ok': ok, 'results': [{'suite': pattern, 'ok': ok, 'output': output}]}, ensure_ascii=False))
    else:
        print(('PASS ' if ok else 'FAIL ') + pattern)
        print(output, end='')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

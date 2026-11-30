"""Measure direct Markdown writes and read-only checks in a temporary workspace."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from catalog import ingest_sources
from manifest import load_manifest
from validation import check_files


def benchmark(existing, pages):
    with tempfile.TemporaryDirectory(prefix='wiki-pages-') as directory:
        root = Path(directory).resolve()
        quote = 'The owner reviews milestones monthly.'
        (root / 'source.txt').write_text(quote, encoding='utf-8')
        ingest_sources(root)
        source = load_manifest(root)['sources']['source.txt']
        folder = root / 'wiki/pages'
        folder.mkdir(parents=True)
        def write_page(number):
            meta = dict(id=f'page-{number}', title=f'Milestones {number}', type='concept',
                        summary='Monthly milestone review.',
                        boundaries={'covered': ['review'], 'not_covered': ['delivery']},
                        sources=[dict(key='source.txt', raw_digest=source['raw_digest'])], links=[])
            front = '\n'.join(f'{k}: {json.dumps(v)}' for k, v in meta.items())
            body = f'## 结论\n\n{quote}\n\n## 要点\n\n{quote}\n\n## 依据\n\n- [source.txt](../raw/{Path(source["raw"]).name})：{quote}\n'
            (folder / f'{number}.md').write_text(f'---\n{front}\n---\n\n{body}', encoding='utf-8')
        for number in range(existing):
            write_page(number)
        started = time.perf_counter()
        for number in range(existing, existing + pages):
            write_page(number)
        write_seconds = time.perf_counter() - started
        started = time.perf_counter()
        report = check_files(root)
        check_seconds = time.perf_counter() - started
        assert not report['errors'], report
        return dict(existing_pages=existing, created_pages=pages,
                    write_seconds=round(write_seconds, 4), check_seconds=round(check_seconds, 4))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--existing', type=int, default=200)
    parser.add_argument('--pages', type=int, default=30)
    args = parser.parse_args()
    if args.existing < 0 or args.pages < 1:
        parser.error('--existing must be nonnegative and --pages positive')
    print(json.dumps(benchmark(args.existing, args.pages), indent=2))

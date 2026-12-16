"""Rank direct Markdown files without an index, writes or dependencies."""
from pathlib import Path

from catalog import raw_is_current
from frontmatter import split_frontmatter
from manifest import load_manifest
from pages import read_pages
import topics
import workflows
from validation import check_files, valid_sources
from workspace import inside_root


def snippet(body, term):
    flat = ' '.join(body.split())
    index = flat.lower().find(term.lower()) if term else 0
    start = max(0, index - 60)
    return ('...' if start else '') + flat[start:start + 180]


def score_text(title, summary, body, terms):
    title, summary, body = title.lower(), summary.lower(), body.lower()
    haystack = f'{title}\n{summary}\n{body}'
    return sum(haystack.count(term) + 5 * title.count(term) + 3 * summary.count(term) for term in terms)


def query_files(root: Path, terms: list[str], *, page_id: str | None = None, limit: int = 5) -> dict:
    terms = [term.lower() for term in terms if term.strip()]
    limit = max(1, limit)
    manifest = load_manifest(root)
    page_data = read_pages(root)
    records, _ = page_data
    checks = check_files(root, manifest=manifest, page_data=page_data)
    diagnostics = checks['errors'] + checks['warnings']
    pages, raws = [], []
    for record in records:
        meta, body = record['meta'], record['body']
        title, summary = str(meta.get('title', '')), str(meta.get('summary', ''))
        score = score_text(title, summary, body, terms)
        if page_id is not None:
            if meta.get('id') != page_id:
                continue
        elif not score:
            continue
        sources = meta.get('sources')
        stable = valid_sources(sources) and all(
            s['key'] in manifest['sources'] and manifest['sources'][s['key']]['status'] == 'ready'
            and manifest['sources'][s['key']]['raw_digest'] == s['raw_digest']
            and raw_is_current(root, manifest['sources'][s['key']]) for s in sources)
        pages.append({'id': meta.get('id'), 'title': title, 'summary': summary, 'type': meta.get('type'),
                      'path': record['path'], 'status': 'stable' if stable else 'stale',
                      'sources': sources, 'score': score, 'snippet': snippet(body, terms[0] if terms else ''),
                      **({'body': body, 'meta': meta} if page_id is not None else {})})
    for key, record in manifest['sources'].items():
        path = inside_root(root, record['raw'], 'raw', 'keep raw inside workspace')
        try:
            _, body = split_frontmatter(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeError) as error:
            diagnostics.append({'code': 'E_RAW', 'path': record['raw'], 'message': str(error)})
            continue
        current = raw_is_current(root, record)
        score = score_text(key, '', body, terms)
        if score:
            raws.append({'key': key, 'path': record['raw'], 'raw_digest': record['raw_digest'],
                         'status': record['status'] if current else 'invalid',
                         'error': record.get('error', '') if current else 'raw integrity check failed',
                         'score': score, 'snippet': snippet(body, terms[0])})
    pages.sort(key=lambda p: (-p['score'], str(p['id']), p['path']))
    raws.sort(key=lambda p: (-p['score'], p['key']))
    return {'pages': pages[:limit], 'raw': raws[:limit], 'topics': topics.match(root, terms, limit),
            'workflows': workflows.match(root, terms, limit), 'diagnostics': diagnostics}

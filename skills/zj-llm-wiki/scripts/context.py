"""Build read-only navigation for source curation."""
from pathlib import Path

from coverage import compute_coverage
from manifest import load_manifest
from pages import read_pages


def source_references(meta: dict):
    sources = meta.get('sources')
    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, dict) and isinstance(source.get('key'), str) and source['key']:
                yield source['key'], source.get('raw_digest')


def build_context(root: Path) -> dict:
    root = root.resolve()
    manifest = load_manifest(root)
    records = manifest['sources']
    page_data = read_pages(root)
    pages, diagnostics = page_data
    status = compute_coverage(root, manifest=manifest, page_data=page_data)
    anomalies = {item['key']: item['message'] for item in status['anomalies']}
    targets = set(status['pending_sources']) | anomalies.keys()
    catalog, references = [], {}
    for page in sorted(pages, key=lambda item: item['path']):
        meta, path = page['meta'], page['path']
        catalog.append({**{field: meta.get(field) for field in ('id', 'title', 'summary', 'boundaries')},
                        'path': path})
        reference = {'id': meta.get('id'), 'path': path}
        for key, digest in source_references(meta):
            references.setdefault(key, {})[path] = reference
            record = records.get(key)
            if record is None or record['status'] != 'ready' or digest != record['raw_digest']:
                targets.add(key)

    sources = []
    for key in sorted(targets):
        record = records.get(key, {})
        sources.append({'key': key, **{field: record.get(field) for field in ('raw', 'raw_digest', 'status')},
                        'error': anomalies.get(key, '' if record else 'source is not registered'),
                        'referenced_pages': list(references.get(key, {}).values())})
    return {'status': status, 'sources': sources, 'pages': catalog, 'diagnostics': diagnostics}

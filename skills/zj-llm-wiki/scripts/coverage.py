"""Immediate coverage facts derived from files and source fingerprints."""
from pathlib import Path

from catalog import raw_is_current
from errors import WikiError
from manifest import load_manifest, save_manifest
from pages import read_pages
from validation import check_files, valid_sources


def record_skip(root: Path, key: str, raw_digest: str, reason: str) -> dict:
    manifest = load_manifest(root)
    record = manifest['sources'].get(key)
    if (record is None or record['status'] != 'ready' or record['raw_digest'] != raw_digest
            or not isinstance(reason, str) or not reason.strip() or not raw_is_current(root, record)):
        raise WikiError('E_SKIP', 'skip requires a current ready raw digest and non-empty reason', 'read current raw before recording a skip')
    fact = {'raw_digest': raw_digest, 'reason': reason.strip()}
    manifest['dispositions'][key] = fact
    save_manifest(root, manifest)
    return fact


def compute_coverage(root: Path, *, manifest: dict | None = None,
                     page_data: tuple[list[dict], list[dict]] | None = None) -> dict:
    if manifest is None:
        manifest = load_manifest(root)
    if page_data is None:
        page_data = read_pages(root)
    checks = check_files(root, manifest=manifest, page_data=page_data)
    pages, _ = page_data
    invalid = {item['path'] for item in checks['errors']}
    covered, skipped, stale, anomalies = set(), [], [], []
    current = {}
    for key, record in manifest['sources'].items():
        current[key] = record['status'] == 'ready' and raw_is_current(root, record)
        if not current[key] or record.get('error'):
            anomalies.append({'key': key, 'status': record['status'], 'message': record.get('error') or 'raw missing or changed'})
    for page in pages:
        sources = page['meta'].get('sources')
        if not valid_sources(sources):
            continue
        is_stale = False
        for source in sources:
            record = manifest['sources'].get(source['key'])
            if (not current.get(source['key']) or record is None
                    or source['raw_digest'] != record['raw_digest']):
                is_stale = True
        if is_stale:
            identity = page['meta'].get('id')
            stale.append(identity if isinstance(identity, str) and identity.strip() else page['path'])
        elif page['path'] not in invalid:
            covered.update(source['key'] for source in sources)
    for key, fact in manifest['dispositions'].items():
        record = manifest['sources'].get(key)
        if current.get(key) and fact['raw_digest'] == record['raw_digest']:
            skipped.append(key)
    pending = sorted(key for key, valid in current.items() if valid and key not in covered and key not in skipped)
    # `complete` stays a mechanical fact: no pending source, no stale page, no
    # anomaly, no check error. It does not imply knowledge was formed — a
    # workspace where every source was skipped has no pages and is still
    # "complete" by this definition. `pages` and `warnings` carry that
    # distinction so a caller cannot read `complete` as semantic coverage.
    warnings = []
    if checks['counts']['pages'] == 0:
        warnings.append({'code': 'W_NO_PAGES',
                         'message': 'no knowledge pages; skip facts alone do not form knowledge',
                         'next': 'create or merge pages, or confirm the sources carry no new facts'})
    elif not covered:
        warnings.append({'code': 'W_NO_COVERED_SOURCE',
                         'message': 'pages exist but none of them cites a current source',
                         'next': 'check page sources and raw_digest, or read why each source was skipped'})
    # 上一轮 ingest 记为「本批未扫到、但磁盘上已不存在」的来源。它们的状态仍是
    # 上次的值，不能混进 anomalies（那是已确认缺失），但也不能看不见。
    unscanned_missing = sorted(manifest.get('unscanned_missing', []))
    if unscanned_missing:
        warnings.append({'code': 'W_UNSCANNED_MISSING',
                         'message': f'{len(unscanned_missing)} source(s) were outside the last ingest scope and are gone from disk',
                         'next': 'ingest the directory that contains them to confirm, then recover or drop them'})
    return {'pending_sources': pending, 'stale_pages': sorted(stale), 'skipped': sorted(skipped),
            'anomalies': anomalies, 'unscanned_missing': unscanned_missing,
            'complete': not (pending or stale or anomalies or checks['errors']),
            'pages': checks['counts']['pages'], 'covered': sorted(covered),
            'warnings': warnings, 'checks': checks}

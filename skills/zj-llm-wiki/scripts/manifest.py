"""Small incremental source manifest, never an authoritative page database."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath

from errors import WikiError
from util import atomic_write
from workspace import inside_root, write_path


def empty_manifest() -> dict:
    return {'schema_version': 1, 'config': {'ingest': {}}, 'sources': {},
            'dispositions': {}, 'unscanned_missing': []}


def source_raw_path(key: str) -> str:
    path = PurePosixPath(key)
    if not key or path.is_absolute() or '..' in path.parts or '\\' in key:
        raise WikiError('E_PATH', 'invalid source key', 'use a workspace-relative POSIX path', 2)
    return f'wiki/raw/{hashlib.sha256(key.encode("utf-8")).hexdigest()}.md'


def validate_manifest(value: dict) -> None:
    if (not isinstance(value, dict) or type(value.get('schema_version')) is not int
            or value['schema_version'] != 1
            or not isinstance(value.get('sources'), dict)
            or not isinstance(value.get('dispositions'), dict)
            or not isinstance(value.get('config'), dict)
            or not isinstance(value['config'].get('ingest'), dict)):
        raise WikiError('E_STATE', 'invalid or unsupported manifest schema', 'restore a valid schema_version=1 manifest; do not overwrite it')
    config = value['config']['ingest']
    if ('max_source_bytes' in config and (type(config['max_source_bytes']) is not int or config['max_source_bytes'] < 0)) or ('auto_install_dependencies' in config and type(config['auto_install_dependencies']) is not bool):
        raise WikiError('E_CONFIG', 'ingest requires nonnegative integer max_source_bytes and boolean auto_install_dependencies')
    for key, record in value['sources'].items():
        if (not isinstance(record, dict) or record.get('key') != key
                or record.get('status') not in ('ready', 'failed', 'unsupported', 'oversize', 'missing')
                or any(not isinstance(record.get(field), str) for field in ('digest', 'raw_digest', 'parser', 'error'))
                or any(type(record.get(field)) is not int or record[field] < 0 for field in ('size', 'mtime_ns'))):
            raise WikiError('E_STATE', f'invalid source record: {key}')
        if record.get('raw') != source_raw_path(key):
            raise WikiError('E_STATE', f'invalid raw path: {key}')
    for key, record in value['dispositions'].items():
        source_raw_path(key)
        if (not isinstance(record, dict) or not isinstance(record.get('raw_digest'), str)
                or not isinstance(record.get('reason'), str) or not record['reason'].strip()):
            raise WikiError('E_STATE', f'invalid skip fact: {key}')
    missing = value.get('unscanned_missing', [])
    if not isinstance(missing, list):
        raise WikiError('E_STATE', 'unscanned_missing must be a list of source keys')
    for key in missing:
        source_raw_path(key)
        if key not in value['sources']:
            raise WikiError('E_STATE', f'unscanned_missing key is not a known source: {key}')
    if len(set(missing)) != len(missing):
        raise WikiError('E_STATE', 'unscanned_missing must not repeat a key')


def manifest_path(root: Path) -> Path:
    inside_root(root, '.wiki', 'state directory', 'keep .wiki inside the workspace')
    old = inside_root(root, '.wiki/wiki.db', 'old database', 'use a new file-first workspace')
    if old.exists():
        raise WikiError('E_STATE', 'old wiki database is not supported', 'use a new workspace; automatic migration is not supported')
    return inside_root(root, '.wiki/manifest.json', 'manifest', 'keep manifest inside the workspace')


def load_manifest(root: Path) -> dict:
    path = manifest_path(root)
    if not path.exists():
        return empty_manifest()
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError) as error:
        raise WikiError('E_STATE', f'cannot read manifest: {error}', 'restore the manifest from a known good copy') from error
    validate_manifest(value)
    return value


def save_manifest(root: Path, manifest: dict) -> None:
    path = write_path(root, '.wiki/manifest.json', 'manifest', 'remove managed state symlinks')
    manifest_path(root)
    # Validate existing bytes first: never silently replace damaged state.
    if path.exists():
        load_manifest(root)
    validate_manifest(manifest)
    atomic_write(path, json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')

"""Workspace scanning and incremental source-to-raw extraction."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from errors import WikiError
from dependencies import ParserDependencies
from frontmatter import split_frontmatter
from ingest import extract_text, MAX_RAW_CHARS
from manifest import load_manifest, save_manifest, source_raw_path
from util import atomic_write, body_digest, digest_bytes
from workspace import inside_root, write_path


def eligible(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts
    return bool(parts) and parts[0] != 'wiki' and not any(p.startswith('.') for p in parts)


def scan_sources(root: Path, only: list[str] | None = None) -> list[Path]:
    root = root.resolve()
    found = set()
    for argument in only or ['.']:
        start = inside_root(root, argument, 'source', 'choose a source inside the workspace')
        if start != root and not eligible(start, root):
            continue
        if start.is_file():
            found.add(start)
        elif start.is_dir():
            for directory, dirs, files in os.walk(start, followlinks=False):
                parent = Path(directory)
                dirs[:] = [name for name in dirs if eligible(parent / name, root)
                           and not (parent / name).is_symlink()]
                for name in files:
                    path = parent / name
                    if eligible(path, root):
                        inside_root(root, path, 'source', 'remove external source symlinks')
                        found.add(path)
    return sorted(found)


def raw_is_current(root: Path, record: dict) -> bool:
    if not record.get('raw_digest'):
        return False
    path = inside_root(root, record['raw'], 'raw', 'keep raw inside workspace')
    try:
        meta, body = split_frontmatter(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError):
        return False
    return (body_digest(body) == record['raw_digest']
            and meta.get('raw_digest') == record['raw_digest']
            and meta.get('source') == record['key']
            and meta.get('source_digest') == record['digest'])


def ingest_sources(root: Path, *, only: list[str] | None = None,
                   force: bool = False, dry_run: bool = False) -> dict:
    root = root.resolve()
    manifest = load_manifest(root)
    files = scan_sources(root, only)
    result = {key: [] for key in ('ingested', 'unchanged', 'failed', 'unsupported',
                                  'oversize', 'vanished', 'unscanned_missing',
                                  'dependencies', 'truncated')}
    if dry_run:
        result['would_scan'] = [str(path.relative_to(root)) for path in files]
        return result
    config = manifest['config']['ingest']
    limit = config.get('max_source_bytes', 50_000_000)
    dependencies = ParserDependencies(root, auto_install=config.get('auto_install_dependencies', True))
    seen = set()
    for path in files:
        key = path.relative_to(root).as_posix()
        seen.add(key)
        old = manifest['sources'].get(key, {})
        record = dict(old)
        record.update(key=key, raw=source_raw_path(key), error='')
        record.setdefault('raw_digest', '')
        record.setdefault('parser', '')
        record.setdefault('digest', '')
        record.setdefault('size', 0)
        record.setdefault('mtime_ns', 0)
        try:
            stat = path.stat()
            record.update(size=stat.st_size, mtime_ns=stat.st_mtime_ns)
            if limit and stat.st_size > limit:
                record.update(status='oversize', digest='', error=f'source exceeds {limit} bytes')
                result['oversize'].append(key)
            else:
                data = path.read_bytes()
                record['digest'] = digest_bytes(data)
                if (not force and old.get('status') == 'ready'
                        and old.get('digest') == record['digest'] and raw_is_current(root, old)):
                    result['unchanged'].append(key)
                    if old.get('error') == 'truncated':
                        result['truncated'].append(key)
                    continue
                temporary = inside_root(root, '.wiki/tmp', 'parser temporary files', 'keep temporary files in workspace')
                temporary.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=temporary) as work:
                    text, parser = extract_text(path, data, temp_dir=Path(work), dependencies=dependencies)
                if not text.strip():
                    record.update(status='unsupported', error='no extractable text')
                    result['unsupported'].append(key)
                else:
                    truncated = len(text) > MAX_RAW_CHARS
                    text = text[:MAX_RAW_CHARS].strip()
                    record.update(parser=parser, raw_digest=body_digest(text), status='ready',
                                  error='truncated' if truncated else '')
                    meta = {'source': key, 'source_digest': record['digest'],
                            'raw_digest': record['raw_digest'], 'parser': parser}
                    raw = '---\n' + '\n'.join(f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in meta.items()) + '\n---\n\n' + text + '\n'
                    target = write_path(root, record['raw'], 'raw', 'remove managed raw symlinks')
                    atomic_write(target, raw)
                    result['ingested'].append(key)
                    if truncated:
                        result['truncated'].append(key)
        except (OSError, ValueError, RuntimeError, WikiError, LookupError, BadZipFile, ParseError) as error:
            if isinstance(error, WikiError) and error.code == 'E_PATH':
                raise
            record.update(status='failed', error=str(error))
            result['failed'].append(key)
        manifest['sources'][key] = record
        # 每 200 份落一次清单，避免每份都重写整个 manifest（O(N²)）。
        if len(seen) % 200 == 0:
            save_manifest(root, manifest)
    for key, record in manifest['sources'].items():
        scopes = [inside_root(root, item, 'scope', 'choose workspace scope') for item in only or ['.']]
        source_path = root / key
        in_scope = any(source_path == scope or source_path.is_relative_to(scope) for scope in scopes)
        if key not in seen and in_scope:
            record.update(status='missing', error='source is missing')
            result['vanished'].append(key)
        elif key not in seen and not source_path.exists():
            # 本批没扫到这个 key，但文件系统上确实已不存在：不是 missing 的证据
            # （没扫过就无法确认它曾属于本批范围），但也不是仍然存在。只做
            # exists() 判定，不解析、不读内容，清单状态保持不变。
            result['unscanned_missing'].append(key)
    # 每次 ingest 整体覆盖：文件恢复后必须从清单里消失，不能只增不减。
    manifest['unscanned_missing'] = result['unscanned_missing']
    result['dependencies'] = dependencies.events
    save_manifest(root, manifest)
    return result

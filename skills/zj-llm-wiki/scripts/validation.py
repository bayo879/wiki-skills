"""Read-only structural and verbatim-evidence checks for editable pages."""
from pathlib import Path
import re
from urllib.parse import unquote

from catalog import raw_is_current
from errors import WikiError
from frontmatter import split_frontmatter
from manifest import load_manifest
from pages import read_pages
from util import body_digest
from workspace import inside_root

SECTIONS = {'concept': ['结论', '要点'], 'entity': ['结论', '关键信息'],
            'process': ['结论', '步骤', '注意事项']}
EVIDENCE_ROW = re.compile(r'^- \[(.+)\]\(([^)]+)\)[：:]\s*(.*)$')
# 续行只能是更深的缩进（Markdown 子列表即嵌套列表）或普通缩进段落；顶格行另起一条。
CONTINUATION = re.compile(r'^([ \t]+)\S')


def normalized(text):
    """Strip whitespace and Markdown block markers so quotes survive formatting.

    Only structure characters are removed: list bullets, heading hashes, block
    quote marks and table pipes. Their content is kept, so a bulleted raw list
    and a flattened quote still compare equal.
    """
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = [re.sub(r'^[\s>|#\-*+]+', '', line).rstrip() for line in text.split('\n')]
    return re.sub(r'\s+', '', '\n'.join(lines))


def valid_sources(value):
    return (isinstance(value, list) and bool(value)
            and all(isinstance(s, dict) and isinstance(s.get('key'), str) and s['key']
                    and isinstance(s.get('raw_digest'), str) and s['raw_digest'] for s in value))


def evidence_entries(section):
    """Yield (key, raw target, quote) for each evidence item in the 依据 section.

    An item starts with `- [key](path)：`; deeper-indented following lines are
    continuation lines of the same quote, which is how multi-line raw content
    (lists, wrapped paragraphs) is quoted verbatim. Any other line — a plain
    paragraph, a horizontal rule, or a nested heading the author writes as a
    note — is skipped instead of failing the page: the section is prose, and
    only bullet items are evidence.
    """
    current = None
    for line in section.split('\n'):
        match = EVIDENCE_ROW.match(line)
        if match:
            if current is not None:
                yield current
            key, target, quote = match.groups()
            current = (key, target, [quote])
            continue
        continuation = CONTINUATION.match(line)
        if current is not None and continuation:
            current[2].append(line.strip())
            continue
        if current is not None:
            yield current
            current = None
    if current is not None:
        yield current


def check_files(root: Path, *, manifest: dict | None = None,
                page_data: tuple[list[dict], list[dict]] | None = None) -> dict:
    if manifest is None:
        manifest = load_manifest(root)
    records, diagnostics = read_pages(root) if page_data is None else page_data
    errors = list(diagnostics)
    warnings = []
    for key, record in manifest['sources'].items():
        if record['raw_digest'] and not raw_is_current(root, record):
            errors.append({'code': 'E_RAW', 'path': record['raw'],
                           'message': f'raw missing or inconsistent with manifest: {key}'})
    ids = {}
    for page in records:
        meta = page['meta']
        identity = meta.get('id')
        if isinstance(identity, str) and identity.strip():
            ids.setdefault(identity, []).append(page['path'])
    for page in records:
        path, meta, body = page['path'], page['meta'], page['body']
        def report(code, message):
            errors.append({'code': code, 'path': path, 'message': message})
        identity = meta.get('id')
        if not isinstance(identity, str) or not identity.strip():
            report('E_META', 'id must be non-empty text')
        elif len(ids[identity]) > 1:
            report('E_ID', f'duplicate id: {identity}')
        for field in ['title', 'summary']:
            value = meta.get(field)
            if not isinstance(value, str) or not value.strip() or (field == 'summary' and len(value) > 200):
                report('E_META', f'{field} must be non-empty text; summary max 200 characters')
        kind = meta.get('type')
        if not isinstance(kind, str) or kind not in SECTIONS:
            report('E_META', 'type must be concept, entity or process')
            kind = 'concept'
        boundaries = meta.get('boundaries')
        if (not isinstance(boundaries, dict) or any(not isinstance(boundaries.get(k), list)
                or any(not isinstance(x, str) for x in boundaries[k]) for k in ['covered', 'not_covered'])):
            report('E_META', 'boundaries requires covered/not_covered text arrays')
        links = meta.get('links')
        if not isinstance(links, list) or any(not isinstance(link, str) for link in links):
            report('E_META', 'links must be an id array')
        else:
            for link in links:
                if link not in ids:
                    report('E_LINK', f'unknown page id: {link}')
        headings = re.findall(r'^## (.+?)\s*$', body, re.M)
        for section in SECTIONS[kind] + ['依据']:
            if section not in headings:
                report('E_SECTION', f'missing section: {section}')
        sources = meta.get('sources')
        if not valid_sources(sources):
            report('E_META', 'sources requires non-empty {key,raw_digest} array')
            sources = []
        source_map = {s['key']: s for s in sources}
        evidence = body.split('## 依据\n', 1)[-1] if '## 依据\n' in body else ''
        evidence = re.split(r'^## ', evidence, maxsplit=1, flags=re.M)[0]
        cited = set()
        for key, target, lines in evidence_entries(evidence):
            key = re.sub(r'\\([\\\[\]])', r'\1', key)
            record = manifest['sources'].get(key)
            if key not in source_map or record is None:
                report('E_SOURCE', f'unknown or undeclared source: {key}')
                continue
            cited.add(key)
            quote = '\n'.join(lines)
            try:
                raw_path = inside_root(root, (root / path).parent / unquote(target), 'evidence', 'link to workspace raw')
                expected = inside_root(root, record['raw'], 'raw', 'keep raw in workspace')
                if raw_path != expected:
                    report('E_RAW', f'wrong raw target for {key}')
                    continue
                raw_meta, raw_body = split_frontmatter(raw_path.read_text(encoding='utf-8'))
                if raw_meta.get('source') != key or body_digest(raw_body) != record['raw_digest']:
                    report('E_RAW', f'raw metadata or body changed: {key}')
                if not normalized(quote) or normalized(quote) not in normalized(raw_body):
                    report('E_QUOTE', f'quote not found in raw: {key}')
            except (OSError, UnicodeError, WikiError) as error:
                report('E_RAW', f'cannot read evidence for {key}: {error}')
        for key, source in source_map.items():
            record = manifest['sources'].get(key)
            if record is None:
                report('E_SOURCE', f'unknown source: {key}')
            elif source['raw_digest'] != record['raw_digest'] or record['status'] != 'ready':
                warnings.append({'code': 'W_STALE', 'path': path, 'message': f'stale source: {key}'})
            if key not in cited:
                report('E_QUOTE', f'source has no evidence: {key}')
    return {'errors': errors, 'warnings': warnings, 'counts': {'pages': len(records), 'sources': len(manifest['sources'])}}

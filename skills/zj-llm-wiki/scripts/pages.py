"""Read authoritative Markdown files without caches or mutation."""
from pathlib import Path

from errors import WikiError
from frontmatter import split_frontmatter
from workspace import inside_root


def markdown_files(root: Path, directory: str) -> list[Path]:
    base = inside_root(root, directory, directory, 'keep wiki files inside workspace')
    if not base.exists():
        return []
    paths = []
    for candidate in sorted(base.rglob('*.md')):
        inside_root(root, candidate, 'Markdown file', 'remove external symlinks')
        if candidate.is_file():
            paths.append(candidate)
    return paths


def read_pages(root: Path) -> tuple[list[dict], list[dict]]:
    records, diagnostics = [], []
    for path in markdown_files(root, 'wiki/pages'):
        relative = path.relative_to(root).as_posix()
        try:
            meta, body = split_frontmatter(path.read_text(encoding='utf-8'))
            records.append({'path': relative, 'meta': meta, 'body': body})
        except (OSError, UnicodeError) as error:
            diagnostics.append({'code': 'E_READ', 'path': relative, 'message': str(error)})
    return records, diagnostics

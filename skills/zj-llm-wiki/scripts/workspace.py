"""Filesystem boundary; a wiki has one writer, without a task lock service."""
from pathlib import Path

from errors import WikiError

WIKI_DIR = '.wiki'


def window_safe(root, candidate):
    try:
        Path(candidate).relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def write_path(root, path, what, next_step):
    """Reject symlink aliases before resolving a managed write destination."""
    root = Path(root).resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    for item in [candidate, *candidate.parents]:
        if item == root:
            break
        if item.is_symlink():
            raise WikiError('E_PATH', f'{what} must not use symlinks', next_step, 2)
    return inside_root(root, candidate, what, next_step)


def inside_root(root, path, what, next_step):
    """Resolve existing symlinks as well as lexical traversal before use."""
    root = Path(root).resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    if not window_safe(root, candidate):
        raise WikiError('E_PATH', f'{what} escapes the workspace root', next_step, 2)
    return candidate

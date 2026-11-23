"""Filesystem boundary: wiki operations stay inside the session workspace."""

import atexit
import errno
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from stat import S_ISREG

from errors import WikiError

WIKI_DIR = ".wiki"
TMP_SUBDIR = "tmp"
LOCK_NAME = "lock"
LOCK_WAIT_SECONDS = 5.0
LOCK_POLL_SECONDS = 0.05
# `os.kill(pid, 0)` 只在 POSIX 上能安全回答「还活着吗」；其他平台一律视为未知，
# 陈旧判定退回时间阈值。
LOCK_LIVENESS_PROBE = os.name == "posix"
# Windows 没有安全的进程存活探测：崩掉的锁只能靠时间判断，宁可长一点。
LOCK_STALE_SECONDS = 30 * 60
# 锁里读不出持有者身份（旧版本遗留的空锁，或文件系统不支持硬链接时的兜底窗口）
# 不等于没人持有：先按占用处理，超过这个宽限期才认作陈旧。
LOCK_EMPTY_GRACE_SECONDS = 10.0
# `os.link` 在这些 errno 上表示文件系统不支持硬链接，可以退回独占创建。
_UNSUPPORTED_LINK_ERRNOS = tuple(
    value for value in (
        getattr(errno, name, None)
        for name in ("EPERM", "EOPNOTSUPP", "ENOSYS", "EXDEV", "EMLINK")
    )
    if value is not None
)


def window_safe(root, candidate):
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def inside_root(root, path, what, next_step):
    """Resolve a command argument and reject anything outside the wiki root."""
    candidate = Path(str(path))
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    if not window_safe(root, candidate):
        raise WikiError("E_PATH", f"{what} escapes the workspace root", next_step, 2)
    return candidate


def dry_store(root):
    """Throwaway store under `<root>/.wiki/tmp/`, removed when the process exits."""
    wiki_dir = root / WIKI_DIR
    existed = wiki_dir.exists()
    parent = wiki_dir / TMP_SUBDIR
    parent.mkdir(parents=True, exist_ok=True)
    store = Path(tempfile.mkdtemp(prefix="dry-", dir=str(parent)))
    atexit.register(cleanup_dry_store, store, root, existed)
    return store


def cleanup_dry_store(store, root, wiki_existed):
    shutil.rmtree(store, ignore_errors=True)
    tmp_dir = root / WIKI_DIR / TMP_SUBDIR
    try:
        tmp_dir.rmdir()
    except OSError:
        return
    if not wiki_existed:
        try:
            (root / WIKI_DIR).rmdir()
        except OSError:
            pass


def lock_path(root):
    return Path(root) / WIKI_DIR / LOCK_NAME


def _pid_alive(pid):
    """Whether ``pid`` still runs; Windows can only answer "unknown" (True)."""
    if os.name != "posix":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OverflowError, ValueError):
        return False
    except OSError:
        return False
    return True


def _read_lock_pid(path):
    """Return the recorded pid, or None when the lock carries no usable record."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    handle = os.open(path, flags)
    try:
        data = os.read(handle, 64)
    finally:
        os.close(handle)
    try:
        return int(data.split()[0])
    except (ValueError, IndexError):
        return None


def lock_is_stale(path, stat=None):
    """Whether the lock's owner is gone.

    Liveness comes first: a lock whose recorded pid still runs is held, however
    old the file is — a long ingest or a slow submit can legitimately run past
    any age threshold, and breaking its lock would let two writers in. Age is
    only the fallback for locks that cannot be judged by pid: no readable owner
    record (old versions, or a filesystem without hard links) and platforms
    where probing a process is unsafe.
    """
    if stat is None:
        try:
            stat = os.lstat(path)
        except OSError:
            return False
    if not S_ISREG(stat.st_mode):
        return False
    age = time.time() - stat.st_mtime
    try:
        pid = _read_lock_pid(path)
    except OSError:
        # 读不出内容（权限、I/O 错误）：当成没有身份记录，交给时间兜底。
        return age > LOCK_STALE_SECONDS
    if pid is None:
        # 没有身份记录不等于没人持有：先给创建者宽限期，别把刚建好的锁删掉。
        return age > LOCK_EMPTY_GRACE_SECONDS
    if pid <= 0:
        return True
    if not LOCK_LIVENESS_PROBE:
        # 平台不支持安全判活（见 `_pid_alive`），只能按时间兜底。
        return age > LOCK_STALE_SECONDS
    return not _pid_alive(pid)


def _lstat_or_none(path):
    try:
        return os.lstat(path)
    except OSError:
        return None


def _publish_lock(path):
    """Create `path` with its owner record already inside.

    POSIX 不能在独占创建的同时写入内容，所以身份记录先写进一个私有临时名，
    再用 `os.link` 原子发布：锁要么不存在，要么带着 pid，没有“存在但为空”的中间态。
    `link` 撞上已有名字抛 `FileExistsError`，与 `O_EXCL` 创建失败是同一个判决。
    """
    record = f"{os.getpid()} {int(time.time())}\n".encode("utf-8")
    temp = path.with_name(f"{path.name}.{os.getpid()}.{os.urandom(4).hex()}")
    try:
        handle = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        try:
            os.write(handle, record)
        finally:
            os.close(handle)
        try:
            os.link(temp, path)
        except OSError as error:
            # 文件系统不支持硬链接时退回独占创建；空内容窗口由 lock_is_stale 的宽限期兜住。
            if error.errno not in _UNSUPPORTED_LINK_ERRNOS:
                raise
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            try:
                os.write(handle, record)
            finally:
                os.close(handle)
    finally:
        try:
            temp.unlink()
        except OSError:
            pass


def _sweep_lock_temp_files(path):
    """清掉创建者在 unlink 之前崩掉时留下的 `lock.<pid>.<rand>`。"""
    prefix = path.name + "."
    try:
        entries = list(path.parent.iterdir())
    except OSError:
        return
    now = time.time()
    for entry in entries:
        if not entry.name.startswith(prefix):
            continue
        parts = entry.name[len(prefix):].split(".")
        if len(parts) != 2 or not parts[0].isdigit() or len(parts[1]) != 8:
            continue
        try:
            stat = os.lstat(entry)
            if S_ISREG(stat.st_mode) and now - stat.st_mtime > LOCK_STALE_SECONDS:
                entry.unlink()
        except OSError:
            continue


@contextmanager
def workspace_lock(root, wait=None):
    """Serialize wiki writers with an exclusive `.wiki/lock` file.

    The lock is published by hard-linking a temp file that already holds the
    owner record, so the file never exists without a pid: every process,
    including a second copy of the CLI, either fails the link or reads the
    owner. A lock whose owner died is broken once, using the recorded pid on
    POSIX and an age threshold where that check is unsafe.
    """
    path = lock_path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise WikiError(
            "E_HEALTH",
            f"workspace is not writable: {error}",
            "run the command from a writable directory inside the workspace",
            1,
            section="工作区不可写",
        ) from error
    deadline = time.monotonic() + (LOCK_WAIT_SECONDS if wait is None else wait)
    holder = None
    while True:
        # 锁已存在时先不建临时文件：直接进占用分支，才能把“删不掉的陈旧锁”报成
        # E_STATE，而不是把目录不可写误报成 E_HEALTH。
        if _lstat_or_none(path) is None:
            try:
                _publish_lock(path)
            except FileExistsError:
                pass
            except OSError as error:
                if _lstat_or_none(path) is None:
                    raise WikiError(
                        "E_HEALTH",
                        f"workspace is not writable: {error}",
                        "run the command from a writable directory inside the workspace",
                        1,
                        section="工作区不可写",
                    ) from error
            else:
                # 记住自己发布的那个文件：交出锁时只能删它，不能删别人接管后的新锁。
                holder = _lstat_or_none(path)
                break

        # 先看时限：锁一直存在时，任何后续分支都不能绕过 deadline。
        if time.monotonic() >= deadline:
            try:
                holder_pid = _read_lock_pid(path)
            except OSError:
                holder_pid = None
            who = f"pid {holder_pid}" if holder_pid and holder_pid > 0 else "owner unknown"
            raise WikiError(
                "E_BUSY",
                f"another wiki process is working in this workspace ({who})",
                # 判活是引擎的事：持有者死了下一条命令自动接管，不需要谁来判断或手删。
                "wait for it to finish; a lock left by a dead process is taken over "
                "automatically, so nothing here needs deleting by hand",
                4,
            )

        try:
            stat = os.lstat(path)
        except FileNotFoundError:
            continue
        except OSError as error:
            raise WikiError(
                "E_STATE",
                f"cannot inspect workspace lock: {error}",
                "remove .wiki/lock if no wiki process is running",
                3,
                section="工作区被占用",
            ) from error

        # 目录、FIFO、设备文件都不是锁；绝不 read_text，也不尝试删除。
        if not S_ISREG(stat.st_mode):
            raise WikiError(
                "E_STATE",
                f"workspace lock is not a regular file: {path}",
                "inspect it after checking nothing else uses this workspace: the engine "
                "will not read or delete a lock that is not a regular file",
                3,
                section="工作区被占用",
            )

        if lock_is_stale(path, stat):
            try:
                current = os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError as error:
                raise WikiError(
                    "E_STATE",
                    f"cannot inspect workspace lock: {error}",
                    "remove .wiki/lock if no wiki process is running",
                    3,
                    section="工作区被占用",
                ) from error
            identity = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if (current.st_dev, current.st_ino, current.st_mtime_ns,
                    current.st_size) != identity:
                # 判陈旧期间锁已被替换，重新走一遍，避免删掉新持有者的锁。
                continue
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            except OSError as error:
                raise WikiError(
                    "E_STATE",
                    f"the lock's owner is gone but {path.name} cannot be removed: {error}",
                    "fix the file permissions or the read-only mount so it can be deleted",
                    3,
                    section="工作区被占用",
                ) from error
            continue

        time.sleep(LOCK_POLL_SECONDS)
    _sweep_lock_temp_files(path)
    try:
        yield
    finally:
        current = _lstat_or_none(path)
        # 锁已经不是我们发布的那一个，说明中途被接管过：别删掉新持有者的锁。
        # 这里不能用 return 提前退出——在生成器的 finally 里 return 会吞掉 with 体内的异常。
        ours = holder is None or current is None or (
            (current.st_dev, current.st_ino) == (holder.st_dev, holder.st_ino)
        )
        if ours:
            try:
                path.unlink()
            except OSError:
                pass

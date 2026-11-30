"""Content digests and atomic UTF-8 writes."""
import hashlib
import os
import tempfile


def digest_bytes(data):
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def digest_text(text):
    return digest_bytes(text.encode("utf-8", "replace"))


def body_digest(text):
    """Hash normalized raw body text, excluding frontmatter."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return digest_text(text.lstrip("\n").rstrip())


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise

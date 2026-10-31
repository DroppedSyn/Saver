"""Filesystem helpers: atomic writes, hashing, and the test write-guard (§6.5, §16.2)."""

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

CHUNK = 1024 * 1024


def guard_write(path: Path) -> None:
    """Raise RuntimeError if SAVER_TEST_FORBIDDEN forbids writing to path (no-op otherwise)."""
    forbidden = os.environ.get("SAVER_TEST_FORBIDDEN")
    if not forbidden:
        return
    p = Path(path).resolve()
    tmp = Path(tempfile.gettempdir()).resolve()
    for root in filter(None, forbidden.split(":")):
        r = Path(root).resolve()
        if p.is_relative_to(r) and not (p.is_relative_to(tmp) and not r.is_relative_to(tmp)):
            raise RuntimeError(f"test isolation: refusing to write to {p} (inside {r})")


def fsync_dir(path: Path) -> None:
    """fsync a directory so renames inside it are durable."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write_bytes(path: Path, data: bytes, *, backup_suffix: str | None = None) -> None:
    """Write data to path atomically; optionally keep the previous content as path+backup_suffix."""
    path = Path(path)
    guard_write(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if backup_suffix and path.exists():
            bak = path.with_name(path.name + backup_suffix)
            bak_tmp = bak.with_name(bak.name + ".tmp")
            guard_write(bak)
            shutil.copy2(path, bak_tmp)
            bak_tmp.replace(bak)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    fsync_dir(path.parent)


def atomic_write_json(path: Path, obj: Any, *, backup_suffix: str | None = None) -> None:
    """Serialize obj as stable, pretty JSON and write it atomically."""
    text = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    atomic_write_bytes(path, text.encode("utf-8"), backup_suffix=backup_suffix)


def sha256_file(path: Path) -> tuple[str, int]:
    """Return (sha256 hex, size) of a file, streamed."""
    h = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def copy_with_hash(src: Path, dst: Path) -> tuple[str, int]:
    """Copy src to dst (creating parents) while hashing; return (sha256 hex, size)."""
    dst = Path(dst)
    guard_write(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    size = 0
    with Path(src).open("rb") as fi, dst.open("wb") as fo:
        while chunk := fi.read(CHUNK):
            h.update(chunk)
            size += len(chunk)
            fo.write(chunk)
    return h.hexdigest(), size


def replace(src: Path, dst: Path) -> None:
    """Guarded rename over dst."""
    guard_write(dst)
    Path(src).replace(dst)


def unlink(path: Path, *, missing_ok: bool = True) -> None:
    """Guarded unlink."""
    guard_write(path)
    Path(path).unlink(missing_ok=missing_ok)


def rmtree_quiet(path: Path) -> None:
    """Guarded recursive delete that ignores errors."""
    guard_write(path)
    shutil.rmtree(path, ignore_errors=True)

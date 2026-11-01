"""Archive format (§8): <backup_id>.tar.zst holding manifest.json plus files/<rel>."""

import hashlib
import io
import json
import logging
import os
import posixpath
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from saver.core.clock import parse_iso
from saver.core.errors import IntegrityError, StorageError
from saver.core.fsutil import CHUNK, fsync_dir, guard_write
from saver.core.models import FileEntry

log = logging.getLogger("saver.storage")

MANIFEST = "manifest.json"
DAMAGED_HINT = (
    "The backup archive is damaged or was changed outside Saver. Use another backup, and run "
    "'saver check' to look for other problems."
)
WRITE_HINT = "Check free disk space and that the data folder is writable."
PREFIX = "files/"
_TAR_ERRORS = (tarfile.TarError, OSError, EOFError, ValueError)


@dataclass(slots=True)
class SnapshotFile:
    rel: str
    staged: Path
    size: int
    sha256: str
    mtime: float
    role: str
    restore_default: bool


def is_safe_rel(rel: str) -> bool:
    """True if rel is a plain relative POSIX path that cannot escape its root."""
    if not rel or "\\" in rel or "\0" in rel:
        return False
    p = PurePosixPath(rel)
    return not p.is_absolute() and ".." not in p.parts and posixpath.normpath(rel) == rel


def _info(name: str, size: int, mtime: float) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size = size
    info.mtime = int(mtime)
    info.mode = 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.type = tarfile.REGTYPE
    return info


def write_archive(
    dest: Path, manifest: dict[str, Any], files: list[SnapshotFile], level: int
) -> int:
    """Write an archive atomically (tmp + rename + fsync); return its size in bytes."""
    dest = Path(dest)
    guard_write(dest)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
        created = manifest.get("created_at")
        m_mtime = parse_iso(created).timestamp() if isinstance(created, str) else 0
        with tmp.open("wb") as raw:
            with tarfile.open(
                fileobj=raw, mode="w:zst", level=level, format=tarfile.PAX_FORMAT
            ) as tar:
                tar.addfile(_info(MANIFEST, len(data), m_mtime), io.BytesIO(data))
                for sf in files:
                    if not is_safe_rel(sf.rel):
                        raise StorageError(f"unsafe file path in snapshot: {sf.rel!r}")
                    with sf.staged.open("rb") as fo:
                        tar.addfile(_info(PREFIX + sf.rel, sf.size, sf.mtime), fo)
            raw.flush()
            os.fsync(raw.fileno())
        tmp.replace(dest)
    except BaseException as e:
        tmp.unlink(missing_ok=True)
        if isinstance(e, StorageError | KeyboardInterrupt):
            raise
        if isinstance(e, Exception):
            raise StorageError(f"Could not write archive {dest.name}: {e}", hint=WRITE_HINT) from e
        raise
    fsync_dir(dest.parent)
    return dest.stat().st_size


def _hash_stream(fobj: Any) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    while chunk := fobj.read(CHUNK):
        h.update(chunk)
        n += len(chunk)
    return h.hexdigest(), n


def verify_archive(path: Path, expected: list[FileEntry]) -> None:
    """Check files/* members match expected exactly (set, sha, size); raise IntegrityError."""
    want = {e.path: e for e in expected}
    seen: set[str] = set()
    manifest_ok = False
    try:
        with tarfile.open(path, "r:zst") as tar:
            for m in tar:
                if m.name == MANIFEST:
                    f = tar.extractfile(m)
                    if f is None:
                        raise IntegrityError(f"{path.name}: manifest is not a regular file")
                    json.loads(f.read())
                    manifest_ok = True
                    continue
                if not m.name.startswith(PREFIX):
                    raise IntegrityError(f"{path.name}: unexpected member {m.name!r}")
                rel = m.name[len(PREFIX) :]
                if rel not in want:
                    raise IntegrityError(f"{path.name}: unexpected member {m.name!r}")
                if not m.isreg():
                    raise IntegrityError(f"{path.name}: {m.name!r} is not a regular file")
                if rel in seen:
                    raise IntegrityError(f"{path.name}: duplicate member {m.name!r}")
                f = tar.extractfile(m)
                assert f is not None
                sha, size = _hash_stream(f)
                if sha != want[rel].sha256 or size != want[rel].size:
                    raise IntegrityError(f"{path.name}: {rel} is corrupted (checksum mismatch)")
                seen.add(rel)
    except IntegrityError as e:
        e.hint = e.hint or DAMAGED_HINT
        raise
    except FileNotFoundError as e:
        raise IntegrityError(
            f"Archive is missing: {path}",
            hint="The file was moved or deleted outside Saver. Run 'saver check' for details.",
        ) from e
    except (json.JSONDecodeError, *_TAR_ERRORS) as e:
        raise IntegrityError(f"{path.name} is unreadable: {e}", hint=DAMAGED_HINT) from e
    if not manifest_ok:
        raise IntegrityError(f"{path.name}: manifest.json is missing", hint=DAMAGED_HINT)
    missing = sorted(set(want) - seen)
    if missing:
        raise IntegrityError(f"{path.name}: missing files {', '.join(missing)}", hint=DAMAGED_HINT)


def read_manifest(path: Path) -> dict[str, Any]:
    """Read and parse the manifest (the archive's first member)."""
    try:
        with tarfile.open(path, "r:zst") as tar:
            m = tar.next()
            if m is None or m.name != MANIFEST or not m.isreg():
                raise StorageError(f"{Path(path).name}: first member is not manifest.json")
            f = tar.extractfile(m)
            assert f is not None
            data = json.loads(f.read())
    except StorageError:
        raise
    except (json.JSONDecodeError, *_TAR_ERRORS) as e:
        raise StorageError(f"{Path(path).name}: cannot read manifest: {e}") from e
    if not isinstance(data, dict):
        raise StorageError(f"{Path(path).name}: manifest is not an object")
    return data


def extract_members(
    path: Path, rels: list[str], out_dir: Path, expected: dict[str, FileEntry]
) -> dict[str, Path]:
    """Safely extract selected files into out_dir, verifying each; return {rel: path}."""
    out_dir = Path(out_dir)
    out_root = out_dir.resolve()
    for rel in rels:
        if not is_safe_rel(rel):
            raise IntegrityError(f"Refusing unsafe path {rel!r}")
        if rel not in expected:
            raise IntegrityError(f"{rel} is not part of this backup")
    wanted = {PREFIX + rel: rel for rel in rels}
    written: dict[str, Path] = {}
    try:
        with tarfile.open(path, "r:zst") as tar:
            for m in tar:
                rel = wanted.get(m.name)
                if rel is None or rel in written:
                    continue
                if not m.isreg():
                    raise IntegrityError(f"Refusing non-regular member {m.name!r}")
                if posixpath.normpath(m.name) != m.name or not m.name.startswith(PREFIX):
                    raise IntegrityError(f"Refusing unsafe member {m.name!r}")
                dst = out_dir / rel
                if not dst.resolve().is_relative_to(out_root):
                    raise IntegrityError(f"Refusing member escaping the target: {m.name!r}")
                guard_write(dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(m)
                assert src is not None
                written[rel] = dst
                h = hashlib.sha256()
                n = 0
                with dst.open("wb") as fo:
                    while chunk := src.read(CHUNK):
                        h.update(chunk)
                        n += len(chunk)
                        fo.write(chunk)
                exp = expected[rel]
                if h.hexdigest() != exp.sha256 or n != exp.size:
                    raise IntegrityError(f"{rel} is corrupted in the archive (checksum mismatch)")
        missing = sorted(set(rels) - set(written))
        if missing:
            raise IntegrityError(f"Archive is missing files: {', '.join(missing)}")
    except BaseException as e:
        for p in written.values():
            p.unlink(missing_ok=True)
        if isinstance(e, IntegrityError):
            e.hint = e.hint or DAMAGED_HINT
            raise
        if not isinstance(e, Exception):
            raise
        if isinstance(e, (json.JSONDecodeError, *_TAR_ERRORS)):
            raise IntegrityError(f"{Path(path).name} is unreadable: {e}", hint=DAMAGED_HINT) from e
        raise
    return written

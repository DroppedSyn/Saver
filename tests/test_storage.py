import hashlib
import os
import tarfile
from pathlib import Path

import pytest

from saver.core.errors import IntegrityError, StorageError
from saver.core.models import FileEntry
from saver.core.storage import (
    SnapshotFile,
    extract_members,
    is_safe_rel,
    read_manifest,
    verify_archive,
    write_archive,
)
from tests.builders.tars import craft

MTIME = 1_761_939_000.0  # 2025-10-31


def _stage(tmp_path: Path, files: dict[str, bytes]) -> list[SnapshotFile]:
    out = []
    for rel, data in files.items():
        p = tmp_path / "stage" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        out.append(
            SnapshotFile(rel, p, len(data), hashlib.sha256(data).hexdigest(), MTIME, "save", True)
        )
    return out


def _entries(snap: list[SnapshotFile]) -> list[FileEntry]:
    return [FileEntry(s.rel, s.size, s.sha256, "x", s.role, s.restore_default) for s in snap]


FILES = {
    "defaultES2File.txt": b"~\x0bPlayerMoney" * 4000,
    "items.txt": b"items" * 1000,
    "sub/dir/ä.txt": "Peräjärvi".encode(),
}
MANIFEST = {
    "id": "6f1c2d3e-4b5a-4c7d-9e8f-0a1b2c3d4e5f",
    "created_at": "2026-10-31T19:30:00Z",
    "label": "ä",
}


@pytest.fixture
def archive(tmp_path: Path) -> tuple[Path, list[SnapshotFile]]:
    snap = _stage(tmp_path, FILES)
    dest = tmp_path / "backups" / "m" / "default" / "x.tar.zst"
    size = write_archive(dest, MANIFEST, snap, level=10)
    assert size == dest.stat().st_size
    return dest, snap


def test_write_read_verify(archive) -> None:
    dest, snap = archive
    assert read_manifest(dest) == MANIFEST
    verify_archive(dest, _entries(snap))
    with tarfile.open(dest, "r:zst") as tar:
        members = tar.getmembers()
    assert members[0].name == "manifest.json"
    assert [m.name for m in members[1:]] == [f"files/{r}" for r in FILES]
    for m in members[1:]:
        assert (m.mode, m.uid, m.gid, m.uname, m.gname) == (0o644, 0, 0, "", "")
        assert m.mtime == int(MTIME)
    assert not list(dest.parent.glob("*.tmp"))


def test_compression_smaller_than_source(archive) -> None:
    dest, snap = archive
    assert dest.stat().st_size < sum(s.size for s in snap)


def test_sha_mismatch(archive) -> None:
    dest, snap = archive
    entries = _entries(snap)
    entries[0].sha256 = "0" * 64
    with pytest.raises(IntegrityError, match="checksum"):
        verify_archive(dest, entries)


def test_size_mismatch(archive) -> None:
    dest, snap = archive
    entries = _entries(snap)
    entries[1].size += 1
    with pytest.raises(IntegrityError):
        verify_archive(dest, entries)


def test_missing_and_extra_member(archive) -> None:
    dest, snap = archive
    entries = _entries(snap)
    with pytest.raises(IntegrityError, match="missing files"):
        verify_archive(dest, [*entries, FileEntry("gone.txt", 1, "0", "x", "save", True)])
    with pytest.raises(IntegrityError, match="unexpected member"):
        verify_archive(dest, entries[:-1])


def test_unreadable_and_missing_archive(tmp_path: Path) -> None:
    bad = tmp_path / "bad.tar.zst"
    bad.write_bytes(b"not zstd at all")
    with pytest.raises(IntegrityError, match="unreadable"):
        verify_archive(bad, [])
    with pytest.raises(StorageError):
        read_manifest(bad)
    with pytest.raises(IntegrityError, match="missing"):
        verify_archive(tmp_path / "nope.tar.zst", [])


def test_tmp_never_left_on_failure(tmp_path: Path) -> None:
    snap = _stage(tmp_path, {"a.txt": b"aaa"})
    snap[0].staged.unlink()
    dest = tmp_path / "out" / "x.tar.zst"
    with pytest.raises(StorageError):
        write_archive(dest, MANIFEST, snap, level=3)
    assert not dest.exists()
    assert list((tmp_path / "out").iterdir()) == []


def test_unsafe_snapshot_rel_rejected(tmp_path: Path) -> None:
    snap = _stage(tmp_path, {"a.txt": b"aaa"})
    snap[0].rel = "../a.txt"
    with pytest.raises(StorageError, match="unsafe"):
        write_archive(tmp_path / "x.tar.zst", MANIFEST, snap, level=3)
    assert not list(tmp_path.glob("x.tar.zst*"))


def test_extract_selected(archive, tmp_path: Path) -> None:
    dest, snap = archive
    expected = {e.path: e for e in _entries(snap)}
    out = tmp_path / "out"
    got = extract_members(dest, ["sub/dir/ä.txt", "items.txt"], out, expected)
    assert set(got) == {"sub/dir/ä.txt", "items.txt"}
    assert (out / "sub/dir/ä.txt").read_bytes() == FILES["sub/dir/ä.txt"]
    assert not (out / "defaultES2File.txt").exists()


def test_extract_mismatch_deletes_output(archive, tmp_path: Path) -> None:
    dest, snap = archive
    expected = {e.path: e for e in _entries(snap)}
    expected["items.txt"].sha256 = "0" * 64
    out = tmp_path / "out"
    with pytest.raises(IntegrityError):
        extract_members(dest, ["defaultES2File.txt", "items.txt"], out, expected)
    assert not [p for p in out.rglob("*") if p.is_file()]


def _tree(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*")}


@pytest.mark.parametrize(
    ("name", "kind", "payload", "rel"),
    [
        ("files/../evil.txt", "file", b"pwn", "../evil.txt"),
        ("/abs/evil.txt", "file", b"pwn", "/abs/evil.txt"),
        ("files//abs/evil.txt", "file", b"pwn", "/abs/evil.txt"),
        ("files/link", "symlink", "/etc/passwd", "link"),
        ("files/hard", "hardlink", "files/../../outside", "hard"),
        ("files/a\\..\\evil", "file", b"pwn", "a\\..\\evil"),
    ],
)
def test_malicious_members_rejected(tmp_path: Path, name, kind, payload, rel) -> None:
    arc = craft(tmp_path / "evil.tar.zst", [(name, kind, payload)])
    out = tmp_path / "sandbox" / "out"
    out.mkdir(parents=True)
    before = _tree(tmp_path)
    exp = {rel: FileEntry(rel, 3, hashlib.sha256(b"pwn").hexdigest(), "x", "save", True)}
    with pytest.raises(IntegrityError):
        extract_members(arc, [rel], out, exp)
    assert _tree(tmp_path) == before  # nothing written anywhere
    assert not os.path.lexists(out / "link")


def test_member_missing_from_archive(tmp_path: Path) -> None:
    arc = craft(tmp_path / "a.tar.zst", [("files/a", "file", b"pwn")])
    exp = {"b": FileEntry("b", 3, "0", "x", "save", True)}
    with pytest.raises(IntegrityError, match="missing"):
        extract_members(arc, ["b"], tmp_path / "out", exp)


def test_verify_rejects_symlink_and_unknown(tmp_path: Path) -> None:
    arc = craft(tmp_path / "a.tar.zst", [("files/link", "symlink", "/etc/passwd")])
    with pytest.raises(IntegrityError, match="not a regular file"):
        verify_archive(arc, [FileEntry("link", 0, "0", "x", "save", True)])
    arc2 = craft(tmp_path / "b.tar.zst", [("other/x", "file", b"x")])
    with pytest.raises(IntegrityError, match="unexpected"):
        verify_archive(arc2, [])
    arc3 = craft(tmp_path / "c.tar.zst", [], manifest=False)
    with pytest.raises(IntegrityError, match="manifest"):
        verify_archive(arc3, [])
    with pytest.raises(StorageError, match="first member"):
        read_manifest(arc3)


def test_is_safe_rel() -> None:
    assert is_safe_rel("a/b.txt")
    for bad in ("", "/a", "../a", "a/../b", "a\\b", "./a", "a//b"):
        assert not is_safe_rel(bad), bad

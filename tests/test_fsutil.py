import os
from pathlib import Path

import pytest

from saver.core import fsutil
from tests.conftest import REPO


def test_atomic_write_replaces_content(tmp_path: Path) -> None:
    p = tmp_path / "f.json"
    fsutil.atomic_write_bytes(p, b"one")
    fsutil.atomic_write_bytes(p, b"two")
    assert p.read_bytes() == b"two"
    assert not (tmp_path / "f.json.tmp").exists()


def test_crash_before_replace_keeps_old(tmp_path: Path, monkeypatch) -> None:
    p = tmp_path / "f"
    p.write_bytes(b"old")

    def boom(*a, **k):
        raise OSError("simulated crash")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="simulated"):
        fsutil.atomic_write_bytes(p, b"new")
    assert p.read_bytes() == b"old"
    assert not (tmp_path / "f.tmp").exists()


def test_bak_rotation(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    fsutil.atomic_write_bytes(p, b"v1", backup_suffix=".bak")
    assert not (tmp_path / "ledger.json.bak").exists()
    fsutil.atomic_write_bytes(p, b"v2", backup_suffix=".bak")
    assert (tmp_path / "ledger.json.bak").read_bytes() == b"v1"
    fsutil.atomic_write_bytes(p, b"v3", backup_suffix=".bak")
    assert (tmp_path / "ledger.json.bak").read_bytes() == b"v2"
    assert p.read_bytes() == b"v3"
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_json_is_stable(tmp_path: Path) -> None:
    p = tmp_path / "x.json"
    fsutil.atomic_write_json(p, {"b": 1, "a": "ä"})
    assert p.read_text(encoding="utf-8") == '{\n  "a": "ä",\n  "b": 1\n}\n'


def test_hashing_and_copy(tmp_path: Path) -> None:
    src = tmp_path / "src.bin"
    src.write_bytes(b"x" * (fsutil.CHUNK + 5))
    h, n = fsutil.sha256_file(src)
    assert n == fsutil.CHUNK + 5
    h2, n2 = fsutil.copy_with_hash(src, tmp_path / "a" / "b" / "dst.bin")
    assert (h2, n2) == (h, n)
    assert (tmp_path / "a" / "b" / "dst.bin").read_bytes() == src.read_bytes()


def test_guard_blocks_repo_data() -> None:
    # The parent dir doesn't exist, so even a broken guard couldn't create anything here.
    target = REPO / "data" / "__guard_probe_missing_dir__" / "x"
    with pytest.raises(RuntimeError, match="test isolation"):
        fsutil.atomic_write_bytes(target, b"nope")
    assert not target.parent.exists()


def test_guard_blocks_real_home() -> None:
    real_home = Path(os.environ["SAVER_TEST_FORBIDDEN"].split(":")[0])
    with pytest.raises(RuntimeError):
        fsutil.guard_write(real_home / "__nonexistent__" / "f")
    with pytest.raises(RuntimeError):
        fsutil.rmtree_quiet(real_home / "__nonexistent__")


def test_guard_allows_tmp_and_noop_without_env(tmp_path: Path, monkeypatch) -> None:
    fsutil.guard_write(tmp_path / "ok")
    monkeypatch.delenv("SAVER_TEST_FORBIDDEN")
    fsutil.guard_write(REPO / "data" / "whatever")  # no-op without the env var


def test_unlink_and_replace(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("A")
    fsutil.replace(a, b)
    assert b.read_text() == "A" and not a.exists()
    fsutil.unlink(b)
    fsutil.unlink(b)  # missing is fine
    assert not b.exists()


def test_session_layer_survives_monkeypatch_undo(monkeypatch) -> None:
    """Undoing per-test patches must never expose the real data folder."""
    monkeypatch.undo()
    assert not Path(os.environ["SAVER_DATA_DIR"]).resolve().is_relative_to(REPO)
    assert os.environ.get("SAVER_TEST_FORBIDDEN")
    from saver.core import paths

    assert paths.data_root() != REPO / "data"


def test_logging_guarded(monkeypatch) -> None:
    monkeypatch.setenv("SAVER_DATA_DIR", str(REPO / "data"))
    from saver.core.logging_setup import setup_logging

    with pytest.raises(RuntimeError, match="test isolation"):
        setup_logging()

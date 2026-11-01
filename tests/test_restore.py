import hashlib
import os
import shutil
from pathlib import Path

import pytest

from saver.core.errors import (
    GameRunningError,
    IntegrityError,
    LocationNotFoundError,
    RestoreError,
    SaverError,
)
from saver.core.models import BackupKind, EventType
from tests.builders.env import cleanup, make_env
from tests.builders.es2_builder import make_msc_save

DEFAULTS = ["defaultES2File.txt", "graveyard.txt", "items.txt", "meshsave.txt"]


@pytest.fixture
def env(tmp_path, fake_platform):
    e = make_env(tmp_path, fake_platform, money=100.0, days=1)
    yield e
    cleanup()


@pytest.fixture
def svc(env):
    s = env.open()
    yield s
    s.close()


def _state(d: Path) -> dict[str, tuple[str, int]]:
    """{rel: (sha256, mtime_ns)} for every file under d."""
    return {
        p.relative_to(d).as_posix(): (
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_mtime_ns,
        )
        for p in sorted(d.rglob("*"))
        if p.is_file()
    }


def _backup_then_change(svc, env):
    old = svc.create_backup("my_summer_car", label="old").record
    env.clock.advance(minutes=10)
    make_msc_save(env.save_dir, money=999.0, days=5)
    (env.save_dir / "options.txt").write_bytes(b"new options")
    return old


def test_plan_defaults(svc, env) -> None:
    old = _backup_then_change(svc, env)
    plan = svc.restore_plan(old.id)
    assert plan.can_restore and plan.blockers == []
    assert plan.target == env.save_dir and plan.target_exists and plan.target_has_files
    by = {f.path: f for f in plan.files}
    assert sorted(p for p, f in by.items() if f.restore_default) == DEFAULTS
    assert by["defaultES2File.txt"].differs is True
    assert by["meshsave.txt"].differs is False  # unchanged by make_msc_save
    assert by["options.txt"].differs is True
    assert plan.warnings[-1] == "Make sure My Summer Car is fully closed (not just in the menu)."
    assert plan.warnings[0].startswith("Steam Cloud is on.")


def test_restore_default_selection(svc, env) -> None:
    old = _backup_then_change(svc, env)
    sel = [f.path for f in svc.restore_plan(old.id).files if f.restore_default]
    res = svc.restore(old.id, sel, backup_current=True)
    assert res.restored == DEFAULTS
    meta = svc.get_module("my_summer_car").extract_metadata(env.save_dir, svc._ctx("my_summer_car"))
    assert meta["money"].value == 100.0 and meta["days_passed"].value == 1
    assert (env.save_dir / "options.txt").read_bytes() == b"new options"  # not selected
    pre = svc.get(res.pre_restore_id)
    assert pre.kind == BackupKind.PRE_RESTORE and pre.pre_restore_for == old.id
    assert pre.label == "Auto: before restoring old"
    assert pre.game_meta["money"]["value"] == 999.0
    ev = [e for e in svc.ledger.events if e.type == EventType.RESTORE][-1]
    assert ev.details == {
        "files": DEFAULTS,
        "pre_restore_backup": pre.id,
        "target": str(env.save_dir),
    }
    assert not list(env.save_dir.glob(".saver-staging-*"))
    assert (env.save_dir / "steam_autocloud.vdf").exists()  # untouched


def test_mtime_and_mode_preserved(svc, env) -> None:
    old = _backup_then_change(svc, env)
    svc.restore(old.id, ["items.txt"], backup_current=False)
    fe = next(f for f in old.files if f.path == "items.txt")
    from saver.core.clock import iso_from_timestamp

    st = (env.save_dir / "items.txt").stat()
    assert iso_from_timestamp(st.st_mtime) == fe.mtime
    assert st.st_mode & 0o777 == 0o644


def test_partial_selection_leaves_others(svc, env) -> None:
    old = _backup_then_change(svc, env)
    before = _state(env.save_dir)
    res = svc.restore(old.id, ["graveyard.txt"], backup_current=False)
    assert res.restored == ["graveyard.txt"] and res.pre_restore_id is None
    after = _state(env.save_dir)
    changed = {k for k in before if before[k] != after[k]}
    assert changed <= {"graveyard.txt"}


def test_pre_restore_failure_changes_nothing(svc, env, monkeypatch) -> None:
    old = _backup_then_change(svc, env)
    before = _state(env.save_dir)
    n_backups = len(svc.backups())

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(svc, "_create_backup_locked", boom)
    with pytest.raises(RestoreError, match="nothing was restored"):
        svc.restore(old.id, DEFAULTS, backup_current=True)
    assert _state(env.save_dir) == before  # identical bytes and mtimes
    assert len(svc.backups()) == n_backups
    assert not any(e.type == EventType.RESTORE for e in svc.ledger.events)


def test_game_running_blocks(svc, env, fake_platform) -> None:
    old = _backup_then_change(svc, env)
    fake_platform.running.add("mysummercar.exe")
    plan = svc.restore_plan(old.id)
    assert not plan.can_restore and plan.game_running
    assert plan.blockers == ["Close My Summer Car before restoring"]
    before = _state(env.save_dir)
    with pytest.raises(GameRunningError, match="Close My Summer Car"):
        svc.restore(old.id, DEFAULTS, backup_current=True)
    assert _state(env.save_dir) == before


def test_integrity_failure_aborts(svc, env) -> None:
    old = _backup_then_change(svc, env)
    arc = env.data / old.archive
    data = bytearray(arc.read_bytes())
    data[len(data) // 2] ^= 0xFF
    arc.write_bytes(bytes(data))
    before = _state(env.save_dir)
    n = len(svc.backups())
    with pytest.raises(IntegrityError) as ei:
        svc.restore(old.id, DEFAULTS, backup_current=True)
    assert "Use another backup" in (ei.value.hint or "")
    assert _state(env.save_dir) == before
    assert len(svc.backups()) == n  # no pre-restore made


def test_missing_archive_blocks(svc, env) -> None:
    old = _backup_then_change(svc, env)
    (env.data / old.archive).unlink()
    plan = svc.restore_plan(old.id)
    assert plan.blockers == ["The backup archive is missing"]
    with pytest.raises(IntegrityError):
        svc.restore(old.id, DEFAULTS, backup_current=False)


def test_target_missing_is_created(svc, env) -> None:
    old = svc.create_backup("my_summer_car").record
    shutil.rmtree(env.save_dir)
    plan = svc.restore_plan(old.id)
    assert plan.can_restore and not plan.target_exists and not plan.target_has_files
    assert all(f.differs is None and not f.exists_in_target for f in plan.files)
    res = svc.restore(old.id, DEFAULTS, backup_current=True)  # checkbox irrelevant
    assert res.pre_restore_id is None
    assert sorted(p.name for p in env.save_dir.iterdir()) == DEFAULTS


def test_moved_location_warning(svc, env) -> None:
    old = svc.create_backup("my_summer_car").record
    moved = env.tmp / "moved"
    shutil.copytree(env.save_dir, moved)
    s = svc.settings.clone()
    s.module_overrides["my_summer_car"] = {"save_dir": str(moved)}
    svc.update_settings(s)
    plan = svc.restore_plan(old.id)
    assert plan.target == moved
    assert plan.warnings[0] == (
        f"The save folder moved since this backup was made: {env.save_dir} → {moved}"
    )
    svc.restore(old.id, ["items.txt"], backup_current=False)
    assert (moved / "items.txt").exists()


def test_location_not_found(svc, env) -> None:
    old = svc.create_backup("my_summer_car").record
    shutil.rmtree(env.steam.root.parent / "SteamLibrary" / "steamapps" / "compatdata")
    plan = svc.restore_plan(old.id)
    assert plan.target is None
    assert plan.blockers == ["Save location not found; set a path override in Settings → Steam"]
    with pytest.raises(LocationNotFoundError):
        svc.restore(old.id, DEFAULTS, backup_current=True)


def test_module_not_loaded(svc, env) -> None:
    old = svc.create_backup("my_summer_car").record
    s = svc.settings.clone()
    svc.update_settings(s)
    svc._report.modules.clear()
    plan = svc.restore_plan(old.id)
    assert plan.blockers[0] == "Module my_summer_car is not loaded"
    assert [f.path for f in plan.files] == [f.path for f in old.files]
    from saver.core.errors import ModuleNotLoadedError

    with pytest.raises(ModuleNotLoadedError):
        svc.restore(old.id, DEFAULTS, backup_current=True)


def test_bad_file_selection(svc, env) -> None:
    old = svc.create_backup("my_summer_car").record
    with pytest.raises(SaverError, match="No files selected"):
        svc.restore(old.id, [], backup_current=False)
    with pytest.raises(SaverError, match=r"Not in this backup: nope\.txt"):
        svc.restore(old.id, ["items.txt", "nope.txt"], backup_current=False)


def test_failure_mid_replace(svc, env, monkeypatch) -> None:
    old = _backup_then_change(svc, env)
    real = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        if ".saver-staging-" in str(src):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated I/O error")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(RestoreError) as ei:
        svc.restore(old.id, DEFAULTS, backup_current=True)
    err = ei.value
    assert err.replaced == ["defaultES2File.txt"]
    assert err.pre_restore_id is not None
    assert err.hint == f"Your previous save is in backup {err.pre_restore_id}"
    assert str(err).startswith("Restore stopped after 1 files")
    assert not list(env.save_dir.glob(".saver-staging-*"))
    ev = [e for e in svc.ledger.events if e.type == EventType.RESTORE][-1]
    assert ev.details["files"] == ["defaultES2File.txt"]


def test_restore_roundtrip_through_pre_restore(svc, env) -> None:
    old = _backup_then_change(svc, env)
    changed_state = _state(env.save_dir)
    res = svc.restore(old.id, DEFAULTS, backup_current=True)
    env.clock.advance(minutes=1)
    svc.restore(res.pre_restore_id, DEFAULTS, backup_current=False)
    after = _state(env.save_dir)
    assert {k: v[0] for k, v in after.items()} == {k: v[0] for k, v in changed_state.items()}

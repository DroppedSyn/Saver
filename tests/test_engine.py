import json
import shutil
import tarfile
from pathlib import Path

import pytest

from saver.core import engine as engine_mod
from saver.core import storage
from saver.core.errors import (
    BackupNotFoundError,
    DuplicateBackupError,
    LocationNotFoundError,
    LockHeldError,
    MissingRequiredFilesError,
    ModuleNotLoadedError,
    SaveChangingError,
    SaverError,
    StarredBackupError,
    StorageError,
)
from saver.core.models import BACKUP_ID_RE, BackupKind, EventType
from saver.core.settings import Settings
from tests.builders.env import cleanup, make_env
from tests.builders.es2_builder import make_msc_save
from tests.builders.modules import stage_modules


@pytest.fixture
def env(tmp_path, fake_platform):
    e = make_env(tmp_path, fake_platform)
    yield e
    cleanup()


@pytest.fixture
def svc(env):
    s = env.open()
    yield s
    s.close()


def _events(svc, etype=None):
    return [e for e in svc.ledger.events if etype is None or e.type == etype]


def test_open_state(svc, env) -> None:
    assert [m.id for m in svc.modules()] == ["my_summer_car"]
    assert svc.load_errors() == []
    assert svc.startup_notices == []
    [loc] = svc.locations("my_summer_car")
    assert loc.exists and loc.path == env.save_dir
    assert [f.rel for f in loc.files] == [
        "defaultES2File.txt",
        "graveyard.txt",
        "items.txt",
        "meshsave.txt",
        "options.txt",
        "trophies.txt",
    ]
    assert loc.missing_required == []
    assert loc.total_size == sum(f.abs.stat().st_size for f in loc.files)
    assert loc.newest_mtime is not None
    assert loc.warnings == ["Steam Cloud is enabled for this game"]
    assert (loc.backup_count, loc.game_running) == (0, False)


def test_backup_happy_path(svc, env) -> None:
    res = svc.create_backup("my_summer_car", label="  first  ", notes="n")
    r = res.record
    assert res.warnings == []
    assert BACKUP_ID_RE.match(r.id)
    assert (r.module_id, r.module_version, r.location_id) == ("my_summer_car", "1.2.0", "default")
    assert r.location_path == str(env.save_dir)
    assert (r.kind, r.label, r.notes, r.created_at) == (
        BackupKind.MANUAL,
        "first",
        "n",
        "2026-10-31T19:30:00Z",
    )
    assert r.file_count == 6 and len(r.files) == 6
    assert r.total_size == sum(f.size for f in r.files)
    assert r.archive == f"backups/my_summer_car/default/{r.id}.tar.zst"
    arc = env.data / r.archive
    assert arc.is_file() and r.archive_size == arc.stat().st_size
    assert r.archive_size < r.total_size
    assert r.game_meta["money"] == {"label": "Money", "value": 2736.99, "display": "2,736.99 mk"}
    assert r.meta_errors == []
    assert {f.path: f.restore_default for f in r.files}["options.txt"] is False
    storage.verify_archive(arc, r.files)
    manifest = storage.read_manifest(arc)
    assert manifest["id"] == r.id
    assert "retention" not in manifest and "starred" not in manifest
    [ev] = _events(svc, EventType.BACKUP)
    assert ev.backup_id == r.id and ev.details["file_count"] == 6
    assert set(ev.details) == {"kind", "file_count", "archive_size", "duration_ms"}
    assert not any((env.data / "tmp").iterdir())
    on_disk = json.loads((env.data / "ledger.json").read_text())
    assert on_disk["backups"][0]["id"] == r.id


def test_backup_starred(svc) -> None:
    r = svc.create_backup("my_summer_car", star=True).record
    assert r.starred and r.starred_at == "2026-10-31T19:30:00Z"
    assert [e.type for e in _events(svc)] == [EventType.BACKUP, EventType.STAR]


def test_required_missing(svc, env) -> None:
    (env.save_dir / "items.txt").unlink()
    with pytest.raises(MissingRequiredFilesError) as ei:
        svc.create_backup("my_summer_car")
    assert ei.value.missing == ["items.txt"]
    assert svc.backups() == []


def test_zero_files(env, fake_platform) -> None:
    mods = env.tmp / "mods"
    stage_modules(mods, "raises_in_metadata")
    (mods / "raises_in_metadata.py").write_text(
        (mods / "raises_in_metadata.py").read_text().replace("required=True", "required=False")
    )
    empty = env.tmp / "empty"
    empty.mkdir()
    Settings.from_dict(
        {
            "extra_module_dirs": [str(mods)],
            "module_overrides": {"raises_in_metadata": {"save_dir": str(empty)}},
        }
    )[0].save(env.data / "settings.json")
    with env.open() as svc, pytest.raises(StorageError, match="Nothing to back up"):
        svc.create_backup("raises_in_metadata")


def test_unknown_module_and_location(svc, env) -> None:
    with pytest.raises(ModuleNotLoadedError):
        svc.create_backup("nope")
    with pytest.raises(LocationNotFoundError):
        svc.create_backup("my_summer_car", "elsewhere")
    shutil.rmtree(env.save_dir)
    with pytest.raises(LocationNotFoundError) as ei:
        svc.create_backup("my_summer_car")
    assert "Settings" in (ei.value.hint or "")


def test_duplicate_refused_and_allowed(svc, env) -> None:
    first = svc.create_backup("my_summer_car").record
    env.clock.advance(minutes=1)
    with pytest.raises(DuplicateBackupError) as ei:
        svc.create_backup("my_summer_car", allow_duplicate=False)
    assert ei.value.existing_id == first.id
    assert svc.check_duplicate("my_summer_car", "default").id == first.id
    # Touching mtimes alone doesn't make it different.
    p = env.save_dir / "items.txt"
    p.write_bytes(p.read_bytes())
    assert svc.check_duplicate("my_summer_car", "default").id == first.id
    second = svc.create_backup("my_summer_car", allow_duplicate=True).record
    assert second.content_hash == first.content_hash
    make_msc_save(env.save_dir, money=1.0)
    assert svc.check_duplicate("my_summer_car", "default") is None
    svc.create_backup("my_summer_car", allow_duplicate=False)
    assert len(svc.backups()) == 3


def test_game_running_warns_only(svc, fake_platform) -> None:
    fake_platform.running.add("mysummercar.exe")
    assert svc.is_game_running("my_summer_car")
    res = svc.create_backup("my_summer_car")
    assert res.warnings == ["My Summer Car is running; the save may be mid-write"]
    assert svc.locations("my_summer_car")[0].game_running


def test_save_changing(svc, env, monkeypatch) -> None:
    calls = {"n": 0}
    real = engine_mod._stat
    sleeps = []

    def flaky(p):
        st = real(p)
        calls["n"] += 1
        if Path(p).name == "items.txt" and calls["n"] % 2 == 0:
            st = type(
                "S",
                (),
                {"st_size": st.st_size + 1, "st_mtime_ns": st.st_mtime_ns, "st_mtime": st.st_mtime},
            )()
        return st

    monkeypatch.setattr(engine_mod, "_stat", flaky)
    monkeypatch.setattr(engine_mod, "_sleep", sleeps.append)
    with pytest.raises(SaveChangingError, match="kept changing"):
        svc.create_backup("my_summer_car")
    assert sleeps == [0.5, 0.5]
    assert svc.backups() == []
    assert not any((env.data / "tmp").iterdir())
    assert not list((env.data / "backups").rglob("*")) if (env.data / "backups").exists() else True


def test_save_changing_then_settles(svc, monkeypatch) -> None:
    real = engine_mod._stat
    state = {"bad": 1}

    def once(p):
        st = real(p)
        if state["bad"] and Path(p).name == "meshsave.txt":
            state["bad"] -= 1
            raise FileNotFoundError(p)
        return st

    monkeypatch.setattr(engine_mod, "_stat", once)
    monkeypatch.setattr(engine_mod, "_sleep", lambda s: None)
    assert svc.create_backup("my_summer_car").record.file_count == 6


def test_metadata_exception(env) -> None:
    mods = stage_modules(env.tmp / "mods", "raises_in_metadata")
    other = make_msc_save(env.tmp / "other_save")
    Settings.from_dict(
        {
            "extra_module_dirs": [str(mods)],
            "module_overrides": {"raises_in_metadata": {"save_dir": str(other)}},
        }
    )[0].save(env.data / "settings.json")
    with env.open() as svc:
        r = svc.create_backup("raises_in_metadata").record
        assert r.game_meta == {}
        assert r.meta_errors == ["ValueError('metadata exploded')"]
        assert r.file_count == 7  # catch-all "*" includes steam_autocloud.vdf for this module


def test_invalid_metadata_entries_dropped(svc, monkeypatch) -> None:
    from saver.module_api import MetaField

    mod = svc.get_module("my_summer_car")
    monkeypatch.setattr(
        type(mod),
        "extract_metadata",
        lambda self, d, ctx: {"ok": MetaField("OK", 1), "bad": "x", 3: MetaField("n", 1)},
    )
    r = svc.create_backup("my_summer_car").record
    assert r.game_meta == {"ok": {"label": "OK", "value": 1, "display": "1"}}
    assert len(r.meta_errors) == 2


def test_snapshot_cleaned_on_failure(svc, env, monkeypatch) -> None:
    def boom(*a, **k):
        raise StorageError("disk full")

    monkeypatch.setattr(engine_mod, "write_archive", boom)
    with pytest.raises(StorageError, match="disk full"):
        svc.create_backup("my_summer_car")
    assert not any((env.data / "tmp").iterdir())
    assert svc.backups() == []


def test_verify_failure_removes_archive(svc, env, monkeypatch) -> None:
    from saver.core.errors import IntegrityError

    def bad_verify(*a, **k):
        raise IntegrityError("corrupt")

    monkeypatch.setattr(engine_mod, "verify_archive", bad_verify)
    with pytest.raises(IntegrityError):
        svc.create_backup("my_summer_car")
    assert not list((env.data / "backups").rglob("*.tar.zst"))


def test_delete_order_and_starred(svc, env, monkeypatch) -> None:
    a = svc.create_backup("my_summer_car", star=True).record
    env.clock.advance(minutes=1)
    b = svc.create_backup("my_summer_car").record
    with pytest.raises(StarredBackupError):
        svc.delete_backup(a.id)
    svc.delete_backup(a.id, force_starred=True)
    assert not (env.data / a.archive).exists()
    ev = _events(svc, EventType.DELETE)[-1]
    assert ev.details == {"reason": "user", "was_starred": True}

    real_unlink = engine_mod.unlink

    def failing_unlink(path, **k):
        raise OSError("simulated crash before unlink")

    monkeypatch.setattr(engine_mod, "unlink", failing_unlink)
    svc.delete_backup(b.id)
    assert svc.backups() == []
    assert (env.data / b.archive).exists()
    svc.close()
    # Restore only this patch. Never monkeypatch.undo(): it would also undo the isolation env.
    monkeypatch.setattr(engine_mod, "unlink", real_unlink)
    with env.open() as again:
        assert again.startup_integrity.orphans == [b.archive]
        assert any(n.action == "adopt" for n in again.startup_notices)


def test_delete_prunes_empty_dirs(svc, env) -> None:
    r = svc.create_backup("my_summer_car").record
    svc.delete_backup(r.id)
    assert not (env.data / "backups" / "my_summer_car").exists()
    assert (env.data / "backups").exists() or True
    with pytest.raises(BackupNotFoundError):
        svc.delete_backup(r.id)


def test_edit(svc) -> None:
    r = svc.create_backup("my_summer_car").record
    svc.update_backup(r.id, label="x" * 200, notes="hello")
    assert svc.get(r.id).label == "x" * 120 and svc.get(r.id).notes == "hello"
    assert _events(svc, EventType.EDIT)[-1].details == {"fields": ["label", "notes"]}
    n = len(svc.ledger.events)
    svc.update_backup(r.id, label="x" * 120)
    assert len(svc.ledger.events) == n  # unchanged → no event


def test_star_unstar(svc) -> None:
    r = svc.create_backup("my_summer_car").record
    svc.set_starred(r.id, True)
    svc.set_starred(r.id, True)  # no-op
    assert [e.type for e in _events(svc)].count(EventType.STAR) == 1
    svc.set_starred(r.id, False)
    assert not svc.get(r.id).starred and svc.get(r.id).starred_at is None
    assert _events(svc)[-1].type == EventType.UNSTAR
    assert svc.backups(starred=False) == [svc.get(r.id)]


def test_integrity_missing_orphan_tmp(svc, env) -> None:
    r = svc.create_backup("my_summer_car").record
    (env.data / r.archive).unlink()
    orphan = env.data / "backups/my_summer_car/default/11111111-2222-4333-8444-555555555555.tar.zst"
    orphan.write_bytes(b"x")
    (env.data / "backups/my_summer_car/default/x.tar.zst.tmp").write_bytes(b"x")
    (env.data / "tmp" / "leftover").mkdir(parents=True)
    staging = env.save_dir / ".saver-staging-dead"
    staging.mkdir()
    rep = svc.integrity_check(clean=True)
    assert rep.missing_archives == [r.id]
    assert rep.orphans == [
        "backups/my_summer_car/default/11111111-2222-4333-8444-555555555555.tar.zst"
    ]
    assert rep.cleaned_tmp == 3
    assert not staging.exists() and not (env.data / "tmp" / "leftover").exists()
    assert _events(svc, EventType.INTEGRITY)[-1].details["missing_archives"] == [r.id]
    assert not svc.archive_exists(r)
    n = len(svc.ledger.events)
    orphan.unlink()
    svc.delete_backup(r.id)
    assert svc.integrity_check(clean=True).found_anything is False
    assert len(svc.ledger.events) == n + 1  # only the delete event; no integrity event


def test_lock_held(svc, env) -> None:
    with pytest.raises(LockHeldError, match="Another Saver command"):
        env.open()
    svc.close()
    with env.open("gui") as g:
        with pytest.raises(LockHeldError, match="Saver GUI is running"):
            env.open()
        assert g.busy is False


def test_settings_update_and_reload(svc, env) -> None:
    s = svc.settings.clone()
    s.compression.level = 3
    assert svc.update_settings(s) is None
    assert Settings.load(env.data / "settings.json")[0].compression.level == 3
    mods = stage_modules(env.tmp / "mods", "good", "wrong_api")
    s.extra_module_dirs = [str(mods)]
    svc.update_settings(s)  # changed module folders → reloaded without an explicit call
    assert {m.id for m in svc.modules()} == {"my_summer_car", "good_game"}
    rep = svc.reload_modules()
    assert set(rep.modules) == {"my_summer_car", "good_game"}
    assert [p.name for p, _ in svc.load_errors()] == ["wrong_api.py"]
    assert svc.locations("good_game") == []  # no prefix for app 111 in the fake steam
    (mods / "good.py").unlink()
    svc.reload_modules()
    assert [m.id for m in svc.modules()] == ["my_summer_car"]


def test_removing_module_folder_unloads_its_modules(svc, env) -> None:
    mods = stage_modules(env.tmp / "mods", "good")
    s = svc.settings.clone()
    s.extra_module_dirs = [str(mods)]
    svc.update_settings(s)
    assert "good_game" in {m.id for m in svc.modules()}
    s.extra_module_dirs = []
    svc.update_settings(s)
    assert [m.id for m in svc.modules()] == ["my_summer_car"]


def test_reload_refused_while_busy(svc) -> None:
    with svc._mutating(), pytest.raises(SaverError, match="Cannot reload"):
        svc.reload_modules()


def test_locate_exception_recorded(env) -> None:
    mods = stage_modules(env.tmp / "mods", "raises_in_locate")
    Settings.from_dict({"extra_module_dirs": [str(mods)]})[0].save(env.data / "settings.json")
    with env.open() as svc:
        assert svc.locations("raises_in_locate") == []
        assert "locate exploded" in svc.module_runtime_errors["raises_in_locate"]


def test_load_errors_become_notice(env) -> None:
    mods = stage_modules(env.tmp / "mods", "syntax_error")
    Settings.from_dict({"extra_module_dirs": [str(mods)]})[0].save(env.data / "settings.json")
    with env.open() as svc:
        [n] = svc.startup_notices
        assert (n.level, n.action) == ("error", "module_errors")
        assert n.details[0].startswith("syntax_error.py: import failed: SyntaxError")


def test_end_to_end_reopen(env) -> None:
    with env.open() as svc:
        ids = []
        for i in range(3):
            make_msc_save(env.save_dir, money=100.0 + i)
            ids.append(svc.create_backup("my_summer_car", label=f"b{i}").record.id)
            env.clock.advance(minutes=5)
        assert [r.id for r in svc.backups()] == ids[::-1]
        svc.set_starred(ids[0], True)
        svc.delete_backup(ids[1])
    with env.open() as svc:
        recs = svc.backups()
        assert [r.id for r in recs] == [ids[2], ids[0]]
        assert [r.label for r in recs] == ["b2", "b0"]
        assert [r.starred for r in recs] == [False, True]
        assert [r.game_meta["money"]["value"] for r in recs] == [102.0, 100.0]
        assert [e.type for e in svc.ledger.events] == [
            EventType.BACKUP,
            EventType.BACKUP,
            EventType.BACKUP,
            EventType.STAR,
            EventType.DELETE,
        ]
        assert svc.startup_notices == []
        with tarfile.open(env.data / recs[0].archive, "r:zst") as t:
            assert t.getnames()[0] == "manifest.json"


def test_resolve_id_prefixes(svc, env) -> None:
    from saver.core.errors import AmbiguousIdError
    from tests.builders.records import make_record

    a = make_record(1)  # 00000000-0000-4000-8000-000000000001
    b = make_record(2)
    svc.ledger.add(a)
    svc.ledger.add(b)
    assert svc.resolve_id(a.id) == a.id
    assert svc.resolve_id(a.id[:-1].upper() + "1") == a.id
    assert svc.resolve_id("00000000-0000-4000-8000-000000000002") == b.id
    with pytest.raises(AmbiguousIdError, match="2 backups start with 0000"):
        svc.resolve_id("0000")
    with pytest.raises(BackupNotFoundError) as ei:
        svc.resolve_id("000")
    assert "at least 4" in (ei.value.hint or "")
    with pytest.raises(BackupNotFoundError):
        svc.resolve_id("ffff")


def test_current_backup_id(svc, env) -> None:
    assert svc.current_backup_id("my_summer_car", "default") is None  # no backups yet
    a = svc.create_backup("my_summer_car").record
    assert svc.current_backup_id("my_summer_car", "default") == a.id
    env.clock.advance(minutes=1)
    b = svc.create_backup("my_summer_car", allow_duplicate=True).record
    assert svc.current_backup_id("my_summer_car", "default") == b.id  # newest identical wins
    (env.save_dir / "trophies.txt").write_bytes(b"new trophy")  # not restore_default → ignored
    assert svc.current_backup_id("my_summer_car", "default") == b.id
    make_msc_save(env.save_dir, money=3.0)
    assert svc.current_backup_id("my_summer_car", "default") is None
    (env.save_dir / "graveyard.txt").unlink()
    assert svc.current_backup_id("my_summer_car", "default") is None
    assert svc.current_backup_id("nope", "default") is None
    shutil.rmtree(env.save_dir)
    assert svc.current_backup_id("my_summer_car", "default") is None


def test_adopt_orphans(svc, env) -> None:
    from saver.core.ledger import Ledger

    a = svc.create_backup("my_summer_car", label="keep me", star=True).record
    env.clock.advance(minutes=1)
    make_msc_save(env.save_dir, money=9.0)
    b = svc.create_backup("my_summer_car", label="lost").record
    # Simulate a lost ledger entry: drop b from the ledger, keep its archive.
    svc.ledger.remove(b.id)
    svc._save_ledger()
    assert svc.integrity_check(clean=False).orphans == [b.archive]
    # A broken file and a damaged archive are reported, never deleted.
    junk = env.data / "backups/my_summer_car/default/junk.tar.zst"
    junk.write_bytes(b"not an archive")
    rep = svc.adopt_orphans()
    assert rep.adopted == [b.id]
    assert [p for p, _ in rep.problems] == ["backups/my_summer_car/default/junk.tar.zst"]
    assert junk.exists()
    got = svc.get(b.id)
    assert (got.label, got.starred, got.is_marked) == ("lost", False, False)
    assert got.archive_size == (env.data / b.archive).stat().st_size
    assert got.content_hash == b.content_hash and got.files == b.files
    assert svc.ledger.events[-1].type == EventType.ADOPT
    assert svc.ledger.events[-1].details == {"archive": b.archive}
    assert Ledger.load(env.data / "ledger.json")[0].has(b.id)  # persisted
    assert svc.get(a.id).starred
    again = svc.adopt_orphans()
    assert again.adopted == [] and len(again.problems) == 1  # only the junk remains


def test_adopt_rejects_damaged_and_duplicates(svc, env) -> None:
    import shutil as sh

    r = svc.create_backup("my_summer_car").record
    arc = env.data / r.archive
    dup = arc.with_name("copy.tar.zst")
    sh.copy(arc, dup)  # same manifest id as an existing record
    rep = svc.adopt_orphans()
    assert rep.adopted == [] and "already in the ledger" in rep.problems[0][1]
    dup.unlink()
    svc.ledger.remove(r.id)
    svc._save_ledger()
    data = bytearray(arc.read_bytes())
    data[len(data) // 2] ^= 0xFF
    arc.write_bytes(bytes(data))
    rep = svc.adopt_orphans()
    assert rep.adopted == [] and rep.problems
    assert arc.exists()


def test_adopt_runs_retention(svc, env) -> None:
    ids = []
    for _ in range(3):
        ids.append(svc.create_backup("my_summer_car", allow_duplicate=True).record.id)
        env.clock.advance(minutes=1)
    s = svc.settings.clone()
    s.retention.keep = 2
    svc.update_settings(s)
    oldest = svc.get(ids[0])
    svc.ledger.remove(oldest.id)
    svc._save_ledger()
    svc.apply_retention()
    assert not any(r.is_marked for r in svc.backups())
    svc.adopt_orphans()
    assert svc.get(oldest.id).is_marked  # beyond keep=2 again

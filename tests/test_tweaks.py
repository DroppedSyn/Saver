"""Save tweaks: module-defined edits of the live save, always after an automatic backup."""

from pathlib import Path

import pytest

from saver.core import engine as engine_mod
from saver.core.errors import GameRunningError, TweakError
from saver.core.models import BackupKind, EventType
from saver.core.module_loader import _validate_class
from saver.es2 import read_scalars
from saver.module_api import FileSpec, GameModule, Tweak
from tests.builders.env import cleanup, make_env

MOD = "my_summer_car"
MAIN = "defaultES2File.txt"


@pytest.fixture
def env(tmp_path, fake_platform):
    e = make_env(tmp_path, fake_platform, windshield_broken=True)
    yield e
    cleanup()


@pytest.fixture
def svc(env):
    s = env.open()
    yield s
    s.close()


def _files(d: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(d.iterdir()) if p.is_file()}


def _broken(d: Path) -> bool:
    return read_scalars((d / MAIN).read_bytes())["WindshieldBroken"]


def test_list_tweaks(svc) -> None:
    t, battery = svc.tweaks(MOD)
    assert (t.tweak_id, t.label, t.value) == ("windshield_broken", "Windshield broken", True)
    # the synthetic save has no car battery, so that tweak has no value
    assert (battery.tweak_id, battery.value) == ("battery_flat", None)


def test_apply_backs_up_then_changes_only_the_main_file(svc, env) -> None:
    before = _files(env.save_dir)
    res = svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    assert res.changed == {"windshield_broken": False} and res.files == [MAIN]
    after = _files(env.save_dir)
    assert [n for n in before if before[n] != after[n]] == [MAIN]
    assert not _broken(env.save_dir)
    assert svc.tweaks(MOD)[0].value is False
    assert not any(p.name.startswith(".saver-staging-") for p in env.save_dir.iterdir())
    assert list((env.data / "tmp").iterdir()) == []

    pre = svc.get(res.pre_tweak_id)
    assert pre.kind == BackupKind.PRE_TWEAK
    assert pre.label == "Auto: before tweak: Windshield broken → off"
    restored_main = {f.path: f.sha256 for f in pre.files}[MAIN]
    from saver.core.fsutil import sha256_file

    assert restored_main != sha256_file(env.save_dir / MAIN)[0]
    [ev] = [e for e in svc.ledger.events if e.type == EventType.TWEAK]
    assert ev.details == {
        "module_id": MOD,
        "location_id": "default",
        "changes": {"windshield_broken": False},
        "files": [MAIN],
        "pre_tweak_backup": pre.id,
    }
    # the pre-tweak backup restores the broken windshield
    svc.restore(pre.id, [MAIN], backup_current=False)
    assert _broken(env.save_dir)


def test_survives_reopen(svc, env) -> None:
    res = svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    svc.close()
    s2 = env.open()
    try:
        assert s2.get(res.pre_tweak_id).kind == BackupKind.PRE_TWEAK
        assert s2.tweaks(MOD)[0].value is False
    finally:
        s2.close()


def test_noop_when_already_set(svc, env) -> None:
    before = _files(env.save_dir)
    res = svc.apply_tweaks(MOD, "default", {"windshield_broken": True})
    assert (res.changed, res.files, res.pre_tweak_id) == ({}, [], None)
    assert svc.backups() == [] and _files(env.save_dir) == before


def test_blocked_while_game_runs(svc, env, fake_platform) -> None:
    fake_platform.running = {"mysummercar.exe"}
    before = _files(env.save_dir)
    with pytest.raises(GameRunningError, match="Close My Summer Car"):
        svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    assert svc.backups() == [] and _files(env.save_dir) == before


@pytest.mark.parametrize("changes", [{"nope": True}, {"windshield_broken": "off"}])
def test_bad_requests(svc, changes) -> None:
    with pytest.raises(TweakError):
        svc.apply_tweaks(MOD, "default", changes)
    assert svc.backups() == []


def test_module_failure_changes_nothing(svc, env) -> None:
    mod = svc.get_module(MOD)

    def boom(save_dir, changes, ctx):
        raise ValueError("WindshieldBroken is not in this save")

    mod.apply_tweaks = boom
    before = _files(env.save_dir)
    with pytest.raises(TweakError, match="not in this save") as ei:
        svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    assert ei.value.hint == "Nothing was changed."
    assert svc.backups() == [] and _files(env.save_dir) == before
    assert list((env.data / "tmp").iterdir()) == []


def test_edit_that_does_not_take_effect_is_rejected(svc, env) -> None:
    mod = svc.get_module(MOD)
    mod.apply_tweaks = lambda save_dir, changes, ctx: (save_dir / MAIN).write_bytes(b"junk")
    before = _files(env.save_dir)
    with pytest.raises(TweakError, match="didn't take effect: Windshield broken"):
        svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    assert svc.backups() == [] and _files(env.save_dir) == before


def test_backup_failure_changes_nothing(svc, env, monkeypatch) -> None:
    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(engine_mod, "write_archive", boom)
    before = _files(env.save_dir)
    with pytest.raises(TweakError, match="Could not back up") as ei:
        svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    assert "disk full" in ei.value.hint
    assert svc.backups() == [] and _files(env.save_dir) == before


def test_save_changing_meanwhile_aborts(svc, env) -> None:
    mod = svc.get_module(MOD)
    real = type(mod).apply_tweaks

    def sneaky(save_dir, changes, ctx):
        real(mod, save_dir, changes, ctx)
        (env.save_dir / "items.txt").write_bytes(b"the game saved meanwhile")

    mod.apply_tweaks = sneaky
    with pytest.raises(TweakError, match="changed while"):
        svc.apply_tweaks(MOD, "default", {"windshield_broken": False})
    assert _broken(env.save_dir)


def test_modules_without_tweaks(svc, monkeypatch) -> None:
    monkeypatch.setattr(type(svc.get_module(MOD)), "tweaks", ())
    assert svc.tweaks(MOD) == []
    with pytest.raises(TweakError):
        svc.apply_tweaks(MOD, "default", {"windshield_broken": False})


class _Base(GameModule):
    id = "x"
    display_name = "X"
    version = "1.0.0"
    include = (FileSpec("*"),)

    def locate(self, ctx):
        return []


def test_loader_validates_tweaks() -> None:
    class Ok(_Base):
        tweaks = (Tweak("a", "A"),)

        def apply_tweaks(self, save_dir, changes, ctx):
            pass

    class NoApply(_Base):
        tweaks = (Tweak("a", "A"),)

    class BadId(Ok):
        tweaks = (Tweak("Bad Id", "A"),)

    class Dup(Ok):
        tweaks = (Tweak("a", "A"), Tweak("a", "B"))

    class NotTweak(Ok):
        tweaks = ("a",)

    class OldApi(_Base):
        api_version = 1

    assert _validate_class(Ok) is None and _validate_class(OldApi) is None
    assert "doesn't implement apply_tweaks" in _validate_class(NoApply)
    assert "invalid tweak id 'Bad Id'" in _validate_class(BadId)
    assert "duplicate tweak ids" in _validate_class(Dup)
    assert "tuple of Tweak" in _validate_class(NotTweak)

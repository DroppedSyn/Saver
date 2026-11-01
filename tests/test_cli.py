import json

import pytest

from saver.cli import main
from saver.core.lock import InstanceLock
from saver.core.settings import Settings
from tests.builders.env import cleanup, make_env
from tests.builders.es2_builder import make_msc_save


@pytest.fixture
def env(tmp_path, fake_platform, monkeypatch):
    e = make_env(tmp_path, fake_platform)
    monkeypatch.setattr("saver.core.engine.get_platform", lambda: fake_platform)
    from saver.core import engine

    real_open = engine.SaverService.open.__func__

    def frozen_open(cls, clock=None, platform=None, lock_role="gui", **kw):
        return real_open(cls, clock or e.clock, platform or fake_platform, lock_role, **kw)

    monkeypatch.setattr(engine.SaverService, "open", classmethod(frozen_open))
    yield e
    cleanup()


def run(capsys, *argv):
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def _backup(capsys, *extra) -> str:
    code, out, err = run(capsys, "backup", "my_summer_car", *extra)
    assert code == 0, err
    return out.split()[2]


def test_version_and_help(capsys) -> None:
    assert run(capsys, "--version")[1].startswith("saver ")
    code, out, _ = run(capsys, "--help")
    assert code == 0 and "restore" in out
    assert run(capsys)[0] == 1
    code, _, err = run(capsys, "bogus")
    assert code == 1 and "invalid choice" in err
    assert run(capsys, "backup")[0] == 1  # missing MODULE


def test_modules(env, capsys) -> None:
    code, out, _ = run(capsys, "modules")
    assert code == 0 and "my_summer_car" in out and "My Summer Car" in out
    data = json.loads(run(capsys, "modules", "--json")[1])
    assert data["modules"][0]["id"] == "my_summer_car" and data["errors"] == []


def test_locations(env, capsys) -> None:
    code, out, _ = run(capsys, "locations")
    assert code == 0
    assert str(env.save_dir) in out
    assert "files:   6 ·" in out
    assert "! Steam Cloud is enabled for this game" in out
    data = json.loads(run(capsys, "locations", "my_summer_car", "--json")[1])
    assert data[0]["found"] and len(data[0]["files"]) == 6
    assert data[0]["path"] == str(env.save_dir)
    assert run(capsys, "locations", "nope")[0] == 1


def test_locations_not_found(env, capsys) -> None:
    import shutil

    shutil.rmtree(env.steam.user_dirs[516750].parents[3])  # compatdata/516750
    code, out, _ = run(capsys, "locations")
    assert code == 0 and "not found" in out and "override" in out


def test_backup_list_show(env, capsys) -> None:
    code, out, err = run(capsys, "backup", "my_summer_car", "--label", "gate B baseline")
    assert code == 0, err
    bid = out.split()[2]
    assert "6 files" in out and "Money: 2,736.99 mk" in out and "Days passed: 1" in out
    code, out, _ = run(capsys, "list")
    assert code == 0
    header, row = out.splitlines()
    assert header.split()[:3] == ["★", "ID", "CREATED"]
    assert bid in row and "manual" in row and "2,736.99 mk" in row and "gate B baseline" in row
    data = json.loads(run(capsys, "list", "--json")[1])
    assert data[0]["id"] == bid
    code, out, _ = run(capsys, "show", bid)
    assert code == 0 and "defaultES2File.txt" in out and "Money: 2,736.99 mk" in out
    d = json.loads(run(capsys, "show", bid, "--json")[1])
    assert d["id"] == bid and d["archive_exists"] is True
    assert run(capsys, "show", "00000000-0000-4000-8000-ffffffffffff")[0] == 1


def test_duplicate_refused(env, capsys) -> None:
    bid = _backup(capsys)
    code, _, err = run(capsys, "backup", "my_summer_car")
    assert code == 1 and bid in err
    assert run(capsys, "backup", "my_summer_car", "--allow-duplicate")[0] == 0


def test_backup_errors(env, capsys) -> None:
    assert run(capsys, "backup", "nope")[0] == 1
    (env.save_dir / "items.txt").unlink()
    code, _, err = run(capsys, "backup", "my_summer_car")
    assert code == 1 and "items.txt" in err


def test_backup_game_running_warns(env, capsys, fake_platform) -> None:
    fake_platform.running.add("mysummercar.exe")
    code, _, err = run(capsys, "backup", "my_summer_car")
    assert code == 0 and "warning: My Summer Car is running" in err


def test_restore_requires_yes(env, capsys) -> None:
    bid = _backup(capsys)
    code, _, err = run(capsys, "restore", bid)
    assert code == 1 and "refusing without --yes" in err
    code, _, err = run(capsys, "delete", bid)
    assert code == 1 and "refusing without --yes" in err


def test_restore_flow(env, capsys, fake_platform) -> None:
    bid = _backup(capsys, "--label", "baseline")
    env.clock.advance(minutes=5)
    make_msc_save(env.save_dir, money=5.0)
    fake_platform.running.add("mysummercar.exe")
    code, _, err = run(capsys, "restore", bid, "--yes")
    assert code == 2 and "Close My Summer Car before restoring" in err
    fake_platform.running.clear()
    code, out, err = run(capsys, "restore", bid, "--yes")
    assert code == 0, err
    assert out.startswith("Restored 4 files")
    pre = out.split()[-1]
    assert "warning: Make sure My Summer Car is fully closed" in err
    code, out, _ = run(capsys, "list")
    assert "pre-restore" in out and pre in out
    env.clock.advance(minutes=5)
    code, out, _ = run(capsys, "restore", pre, "--yes", "--files", "defaultES2File.txt")
    assert code == 0 and "Restored 1 files" in out
    code, _, err = run(capsys, "restore", pre, "--yes", "--files", "nope.txt")
    assert code == 1 and "not in this backup: nope.txt" in err
    code, out, _ = run(capsys, "restore", bid, "--yes", "--all-files", "--no-backup-current")
    assert code == 0 and "Restored 6 files" in out and "kept as backup" not in out


def test_star_edit_delete(env, capsys) -> None:
    bid = _backup(capsys)
    assert run(capsys, "star", bid)[0] == 0
    code, out, _ = run(capsys, "list", "--starred")
    assert bid in out and "kept forever" in out and out.splitlines()[1].startswith("★")
    code, _, err = run(capsys, "delete", bid, "--yes")
    assert code == 1 and "starred" in err
    assert run(capsys, "delete", bid, "--yes", "--force-starred")[0] == 0
    assert run(capsys, "list")[1].strip() == "No backups."
    bid = _backup(capsys)
    assert run(capsys, "edit", bid)[0] == 1
    assert run(capsys, "edit", bid, "--label", "new", "--notes", "n")[0] == 0
    assert json.loads(run(capsys, "show", bid, "--json")[1])["label"] == "new"
    assert run(capsys, "unstar", bid)[0] == 0


def test_retention_and_check(env, capsys) -> None:
    Settings.from_dict({"retention": {"keep": 1}})[0].save(env.data / "settings.json")
    _backup(capsys)
    env.clock.advance(minutes=1)
    code, _, err = run(capsys, "backup", "my_summer_car", "--allow-duplicate")
    assert code == 0 and "warning: 1 backup(s) are now beyond the newest 1" in err
    code, out, err = run(capsys, "retention")
    assert code == 0 and "1 backup(s) are beyond the newest 1" in out
    assert "notice: 1 backup(s) are beyond" in err
    data = json.loads(run(capsys, "retention", "--json")[1])
    assert data["keep"] == 1 and len(data["marked"]) == 1
    assert len(json.loads(run(capsys, "list", "--marked", "--json")[1])) == 1
    code, out, _ = run(capsys, "check")
    assert code == 0 and "All archives present" in out
    code, out, _ = run(capsys, "check", "--adopt-orphans")
    assert code == 0 and "Imported 0 archive(s)" in out


def test_lock_held_exit_3(env, capsys) -> None:
    with InstanceLock(env.data / ".lock", "gui"):
        code, _, err = run(capsys, "list")
    assert code == 3 and "Saver GUI is running" in err


def test_ledger_error_exit_2(env, capsys) -> None:
    env.data.mkdir(parents=True, exist_ok=True)
    (env.data / "ledger.json").write_text("garbage")
    code, _, err = run(capsys, "list")
    assert code == 2 and "unreadable" in err and "hint:" in err


def test_storage_failure_exit_2(env, capsys, monkeypatch) -> None:
    from saver.core.errors import StorageError

    def boom(*a, **k):
        raise StorageError("disk full")

    monkeypatch.setattr("saver.core.engine.write_archive", boom)
    code, _, err = run(capsys, "backup", "my_summer_car")
    assert code == 2 and "disk full" in err


def test_unexpected_error_exit_2(env, capsys, monkeypatch) -> None:
    monkeypatch.setattr("saver.core.engine.SaverService.backups", lambda *a, **k: 1 / 0)
    code, _, err = run(capsys, "list")
    assert code == 2 and "Unexpected error" in err


def test_id_prefix(env, capsys) -> None:
    bid = _backup(capsys)
    code, out, _ = run(capsys, "show", bid[:8])
    assert code == 0 and bid in out
    code, _, err = run(capsys, "star", "ab")
    assert code == 1 and "at least 4" in err


def test_check_adopt_orphans(env, capsys) -> None:
    bid = _backup(capsys)
    from saver.core.ledger import Ledger

    p = env.data / "ledger.json"
    led, _ = Ledger.load(p)
    led.remove(bid)
    led.save(p, env.clock)
    code, out, err = run(capsys, "check")
    assert code == 0 and "untracked archive:" in out and "--adopt-orphans" in out
    assert "notice: 1 untracked archive(s) found" in err
    code, out, _ = run(capsys, "check", "--adopt-orphans")
    assert code == 0 and f"imported: {bid}" in out and "Imported 1 archive(s)" in out
    assert bid in run(capsys, "list")[1]


def test_tweaks(env, capsys) -> None:
    from saver.es2 import read_scalars

    main_file = env.save_dir / "defaultES2File.txt"
    make_msc_save(env.save_dir, windshield_broken=True)
    code, out, _ = run(capsys, "tweaks", "my_summer_car")
    assert code == 0 and "windshield_broken" in out and " on " in out
    code, _, err = run(capsys, "tweaks", "my_summer_car", "--set", "windshield_broken=off")
    assert code == 1 and "without --yes" in err
    code, _, err = run(capsys, "tweaks", "my_summer_car", "--set", "windshield_broken", "--yes")
    assert code == 1 and "TWEAK=on|off" in err
    assert read_scalars(main_file.read_bytes())["WindshieldBroken"] is True
    code, out, err = run(
        capsys, "tweaks", "my_summer_car", "--set", "windshield_broken=off", "--yes"
    )
    assert code == 0, err
    assert "Changed windshield_broken=off in defaultES2File.txt" in out
    assert read_scalars(main_file.read_bytes())["WindshieldBroken"] is False
    code, out, _ = run(capsys, "list")
    assert "pre-tweak" in out
    code, out, _ = run(capsys, "tweaks", "my_summer_car", "--set", "windshield_broken=off", "--yes")
    assert code == 0 and "Nothing to change" in out
    code, out, _ = run(capsys, "tweaks", "my_summer_car", "--json")
    assert json.loads(out)[0]["value"] is False


def test_tweaks_refused_while_running(env, capsys, fake_platform) -> None:
    fake_platform.running = {"mysummercar.exe"}
    code, _, err = run(capsys, "tweaks", "my_summer_car", "--set", "windshield_broken=off", "--yes")
    assert code == 2 and "Close My Summer Car" in err

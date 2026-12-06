from pathlib import Path

import pytest

from saver import es2
from saver.core.module_loader import load_modules, unload_all
from saver.core.resolve import missing_required, resolve_files
from tests.builders.context import SimpleContext
from tests.builders.es2_builder import ES2Writer, make_msc_save
from tests.builders.fake_steam import make_steam_root
from tests.conftest import REPO

MSC = 516750
SUB = "AppData/LocalLow/Amistech/My Summer Car"


@pytest.fixture
def msc():
    report = load_modules([REPO / "modules"])
    assert report.errors == []
    yield report.modules["my_summer_car"].module
    unload_all()


def test_identity(msc) -> None:
    assert (msc.id, msc.display_name, msc.steam_app_id) == ("my_summer_car", "My Summer Car", MSC)
    assert msc.process_names == ("mysummercar.exe",)


def test_locate_same_library(msc, tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path, ["SteamLibrary"], {MSC: 1})
    [loc] = msc.locate(SimpleContext([fs.root]))
    assert loc.location_id == "default"
    assert loc.path == fs.user_dirs[MSC] / SUB
    assert loc.display_name == f"Proton prefix ({tmp_path / 'SteamLibrary'})"


def test_locate_compatdata_in_other_library(msc, tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path, ["Lib1", "Lib2"], {MSC: 1}, compat_in={MSC: 2})
    [loc] = msc.locate(SimpleContext([fs.root]))
    assert (
        loc.path == tmp_path / "Lib2/steamapps/compatdata/516750/pfx/drive_c/users/steamuser" / SUB
    )
    assert loc.display_name == f"Proton prefix ({tmp_path / 'Lib2'})"


def test_locate_override_and_not_found(msc, tmp_path: Path) -> None:
    ctx = SimpleContext([], overrides={"my_summer_car": str(tmp_path / "custom")})
    [loc] = msc.locate(ctx)
    assert loc.path == tmp_path / "custom"
    assert loc.display_name == "Custom path (override)"
    assert msc.locate(SimpleContext([])) == []


def test_resolved_file_set(msc, tmp_path: Path) -> None:
    d = make_msc_save(tmp_path / "save", extra_files=("newthing.dat",))
    files, warnings = resolve_files(msc, d)
    assert warnings == []
    got = {f.rel: (f.spec.role, f.spec.required, f.spec.restore_default) for f in files}
    assert got == {
        "defaultES2File.txt": ("save", True, True),
        "items.txt": ("save", True, True),
        "meshsave.txt": ("save", True, True),
        "graveyard.txt": ("progress", False, True),
        "trophies.txt": ("progress", False, False),
        "options.txt": ("settings", False, False),
        "newthing.dat": ("other", False, False),
    }
    assert missing_required(msc, files) == []


def test_required_missing(msc, tmp_path: Path) -> None:
    d = make_msc_save(tmp_path / "save")
    (d / "items.txt").unlink()
    files, _ = resolve_files(msc, d)
    assert missing_required(msc, files) == ["items.txt"]


def test_metadata(msc, tmp_path: Path) -> None:
    d = make_msc_save(tmp_path / "save", money=12345.5, days=7, permadeath=True, deaths=3)
    meta = msc.extract_metadata(d, SimpleContext())
    assert {k: (v.value, v.display) for k, v in meta.items()} == {
        "money": (12345.5, "12,345.50 mk"),
        "days_passed": (7, "7"),
        "world_day": (2, "2"),
        "world_time": (8, "8"),
        "permadeath": (True, "Yes"),
        "graveyard_entries": (3, "3"),
    }
    assert meta["money"].label == "Money"


def test_default_money_display(msc, tmp_path: Path) -> None:
    meta = msc.extract_metadata(make_msc_save(tmp_path / "s"), SimpleContext())
    assert meta["money"].value == 2736.99
    assert meta["money"].display == "2,736.99 mk"
    assert meta["permadeath"].display == "No"


def test_missing_graveyard_omitted(msc, tmp_path: Path) -> None:
    d = make_msc_save(tmp_path / "save")
    (d / "graveyard.txt").unlink()
    meta = msc.extract_metadata(d, SimpleContext())
    assert "graveyard_entries" not in meta and "money" in meta


def test_malformed_es2_partial_or_empty(msc, tmp_path: Path) -> None:
    d = make_msc_save(tmp_path / "save")
    good = ES2Writer().float("PlayerMoney", 10.0).to_bytes()
    (d / "defaultES2File.txt").write_bytes(good + b"\x7e\x05Stats\xff\xff")
    (d / "graveyard.txt").write_bytes(b"\x00\x01garbage")
    meta = msc.extract_metadata(d, SimpleContext())
    assert set(meta) == {"money"}
    (d / "defaultES2File.txt").write_bytes(b"")
    assert msc.extract_metadata(d, SimpleContext()) == {}


def test_validate_and_notices(msc, tmp_path: Path) -> None:
    d = make_msc_save(tmp_path / "save")
    ctx = SimpleContext()
    assert msc.validate(d, ctx) == ["Steam Cloud is enabled for this game"]
    notices = msc.restore_notices(d, ctx)
    assert len(notices) == 2 and notices[0].startswith("Steam Cloud is on.")
    (d / "steam_autocloud.vdf").unlink()
    (d / "defaultES2File.txt").unlink()
    assert msc.validate(d, ctx) == ["No main save file found (new game, or the character died?)"]
    assert msc.restore_notices(d, ctx) == [
        "Make sure My Summer Car is fully closed (not just in the menu)."
    ]


def test_windshield_tweak(msc, tmp_path: Path) -> None:
    assert [t.tweak_id for t in msc.tweaks] == ["windshield_broken", "battery_flat"]
    d = make_msc_save(tmp_path / "save", windshield_broken=True)
    ctx = SimpleContext()
    assert msc.read_tweaks(d, ctx) == {"windshield_broken": True}
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    msc.apply_tweaks(d, {"windshield_broken": False}, ctx)
    assert msc.read_tweaks(d, ctx) == {"windshield_broken": False}
    after = {p.name: p.read_bytes() for p in d.iterdir()}
    assert [n for n in before if before[n] != after[n]] == ["defaultES2File.txt"]
    assert len(after["defaultES2File.txt"]) == len(before["defaultES2File.txt"])
    assert msc.extract_metadata(d, ctx)["money"].value == 2736.99


def test_windshield_tweak_missing_key_or_file(msc, tmp_path: Path) -> None:
    from saver.es2 import ES2EditError

    d = tmp_path / "save"
    d.mkdir()
    assert msc.read_tweaks(d, SimpleContext()) == {}
    (d / "defaultES2File.txt").write_bytes(ES2Writer().int("StatsDaysPassed", 3).to_bytes())
    assert msc.read_tweaks(d, SimpleContext()) == {}
    with pytest.raises(ES2EditError):
        msc.apply_tweaks(d, {"windshield_broken": False}, SimpleContext())


def test_battery_tweak_charges_every_battery(msc, tmp_path: Path) -> None:
    import struct

    d = make_msc_save(tmp_path / "save", batteries=((16.7, 127.0), (130.0, 130.5)))
    ctx = SimpleContext()
    assert msc.read_tweaks(d, ctx) == {"windshield_broken": False, "battery_flat": True}
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    msc.apply_tweaks(d, {"battery_flat": False}, ctx)
    assert msc.read_tweaks(d, ctx) == {"windshield_broken": False, "battery_flat": False}
    after = {p.name: p.read_bytes() for p in d.iterdir()}
    assert [n for n in before if before[n] != after[n]] == ["items.txt"]
    assert len(after["items.txt"]) == len(before["items.txt"])
    f32 = lambda v: struct.unpack("<f", struct.pack("<f", v))[0]  # noqa: E731
    items = es2.read_scalars(after["items.txt"])
    assert items["battery0Charge"] == f32(127.0) and items["battery1Charge"] == f32(130.5)
    assert items["battery0Discharge"] == f32(0.06) and items["battery0Installed"] is False
    old = es2.read_scalars(before["items.txt"])
    assert {k: v for k, v in items.items() if not k.endswith("Charge")} == {
        k: v for k, v in old.items() if not k.endswith("Charge")
    }


def test_battery_tweak_threshold_and_refusals(msc, tmp_path: Path) -> None:
    from saver.es2 import ES2EditError

    ctx = SimpleContext()
    d = make_msc_save(tmp_path / "ok", batteries=((96.0, 127.0),))
    assert msc.read_tweaks(d, ctx)["battery_flat"] is False
    with pytest.raises(ES2EditError, match="only charge"):
        msc.apply_tweaks(d, {"battery_flat": True}, ctx)
    d = make_msc_save(tmp_path / "none")  # no batteries in items.txt
    assert "battery_flat" not in msc.read_tweaks(d, ctx)
    with pytest.raises(ES2EditError, match="No car battery"):
        msc.apply_tweaks(d, {"battery_flat": False}, ctx)


def test_battery_tweak_through_service(tmp_path: Path, fake_platform) -> None:
    from tests.builders.env import make_env

    env = make_env(tmp_path, fake_platform, batteries=((16.7, 127.0),))
    svc = env.open()
    try:
        states = {t.tweak_id: t.value for t in svc.tweaks("my_summer_car")}
        assert states["battery_flat"] is True
        result = svc.apply_tweaks("my_summer_car", "default", {"battery_flat": False})
        assert result.changed == {"battery_flat": False} and result.pre_tweak_id
        assert {t.tweak_id: t.value for t in svc.tweaks("my_summer_car")}["battery_flat"] is False
    finally:
        svc.close()

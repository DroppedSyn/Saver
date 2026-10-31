import logging
import os
from pathlib import Path

import pytest

from saver.platform.linux import LinuxPlatform
from saver.platform.steam import (
    find_app_install,
    find_compatdata,
    library_paths,
    proton_user_dir,
    resolve_steam_roots,
)
from tests.builders.fake_steam import make_steam_root

MSC = 516750


def test_real_shape_libraries(tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path, ["Lib1", "Lib2"], {MSC: 2})
    libs = library_paths([fs.root])
    assert libs == fs.libs
    assert find_app_install(MSC, libs) == tmp_path / "Lib2"
    assert proton_user_dir(MSC, libs) == fs.user_dirs[MSC]
    assert proton_user_dir(12345, libs) is None


def test_dedupe_aliased_roots(tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path)
    alias = tmp_path / "alias"
    alias.symlink_to(fs.root)
    libs = library_paths([fs.root, alias])
    assert libs == fs.libs
    plat = LinuxPlatform(home=tmp_path / "home")
    (tmp_path / "home/.local/share").mkdir(parents=True)
    (tmp_path / "home/.local/share/Steam").symlink_to(fs.root)
    (tmp_path / "home/.steam").mkdir()
    (tmp_path / "home/.steam/steam").symlink_to(fs.root)
    assert plat.default_steam_roots() == [tmp_path / "home/.local/share/Steam"]


def test_compatdata_in_other_library(tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path, ["Lib1", "Lib2"], {MSC: 1}, compat_in={MSC: 2})
    libs = library_paths([fs.root])
    assert find_compatdata(MSC, libs) == tmp_path / "Lib2/steamapps/compatdata" / str(MSC)
    assert proton_user_dir(MSC, libs) == fs.user_dirs[MSC]


def test_prefers_install_library_when_several(tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path, ["Lib1", "Lib2"], {MSC: 2})
    stale = tmp_path / "Lib1/steamapps/compatdata" / str(MSC) / "pfx"
    stale.mkdir(parents=True)
    assert find_compatdata(MSC, library_paths([fs.root])).parents[2] == tmp_path / "Lib2"


def test_missing_vdf_falls_back_to_root(tmp_path: Path, caplog) -> None:
    fs = make_steam_root(tmp_path, ["Lib1"], {MSC: 0}, write_vdf=False)
    with caplog.at_level(logging.WARNING, logger="saver.steam"):
        libs = library_paths([fs.root])
    assert libs == [fs.root]
    assert "not found" in caplog.text
    assert proton_user_dir(MSC, libs) == fs.user_dirs[MSC]


def test_invalid_vdf_falls_back(tmp_path: Path, caplog) -> None:
    fs = make_steam_root(tmp_path, ["Lib1"], {MSC: 0})
    (fs.root / "steamapps/libraryfolders.vdf").write_text('"libraryfolders" {')
    with caplog.at_level(logging.WARNING, logger="saver.steam"):
        assert library_paths([fs.root]) == [fs.root]
    assert "cannot parse" in caplog.text


def test_nonexistent_library_skipped(tmp_path: Path) -> None:
    fs = make_steam_root(tmp_path, ["Lib1"], {MSC: 1})
    import shutil

    shutil.rmtree(tmp_path / "Lib1")
    assert library_paths([fs.root]) == [fs.root]


def test_resolve_steam_roots_env_replaces(tmp_path: Path, monkeypatch) -> None:
    fs = make_steam_root(tmp_path)
    other = make_steam_root(tmp_path, [], {}, root_name="other")

    class P:
        def default_steam_roots(self) -> list[Path]:
            return [other.root]

    assert os.environ["SAVER_STEAM_ROOTS"] == str(fs.root)
    assert resolve_steam_roots([str(other.root)], P()) == [fs.root]
    monkeypatch.delenv("SAVER_STEAM_ROOTS")
    assert resolve_steam_roots([str(fs.root)], P()) == [fs.root, other.root]
    assert resolve_steam_roots([str(tmp_path / "nope")], P()) == [other.root]


@pytest.fixture
def proc(tmp_path: Path) -> Path:
    root = tmp_path / "proc"
    root.mkdir()

    def add(pid: int, cmdline: bytes, comm: str) -> None:
        d = root / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes(cmdline)
        (d / "comm").write_text(comm + "\n")

    add(100, b"/usr/bin/bash\0", "bash")
    add(
        200,
        b"Z:\\mnt\\peripheralSSD\\SteamLibrary\\steamapps\\common\\"
        b"My Summer Car\\mysummercar.exe\0",
        "wine",
    )
    (root / "self").mkdir()
    (root / "cpuinfo").write_text("")
    return root


def test_wine_backslash_path_matched(proc: Path) -> None:
    p = LinuxPlatform(proc_root=proc)
    assert p.running_processes(["MySummerCar.exe"]) == [(200, "mysummercar.exe")]
    assert p.is_process_running(["mysummercar.exe"])
    assert not p.is_process_running(["othergame.exe"])
    assert not p.is_process_running([])


def test_plain_and_comm_truncation(proc: Path) -> None:
    d = proc / "300"
    d.mkdir()
    (d / "cmdline").write_bytes(b"")  # kernel thread / zombie: empty cmdline
    (d / "comm").write_text("averylongprogra\n")  # 15-char truncation
    p = LinuxPlatform(proc_root=proc)
    assert p.running_processes(["averylongprogramname.exe"]) == [(300, "averylongprogramname.exe")]
    d2 = proc / "400"
    d2.mkdir()
    (d2 / "cmdline").write_bytes(b"mysummercar.exe\0-arg\0")
    assert sorted(p.running_processes(["mysummercar.exe"])) == [
        (200, "mysummercar.exe"),
        (400, "mysummercar.exe"),
    ]


def test_unreadable_proc_entries_ignored(tmp_path: Path) -> None:
    root = tmp_path / "proc"
    (root / "500").mkdir(parents=True)  # no cmdline, no comm
    assert LinuxPlatform(proc_root=root).running_processes(["x.exe"]) == []
    assert LinuxPlatform(proc_root=tmp_path / "missing").running_processes(["x"]) == []


def test_open_folder_uses_xdg_open(monkeypatch, tmp_path: Path) -> None:
    calls = []
    monkeypatch.setattr("subprocess.Popen", lambda args, **kw: calls.append((args, kw)))
    LinuxPlatform().open_folder(tmp_path)
    assert calls[0][0] == ["xdg-open", str(tmp_path)]
    assert calls[0][1]["start_new_session"] is True

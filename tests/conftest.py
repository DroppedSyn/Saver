"""Test isolation guard (§16.2): tests must never touch real user paths."""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
# Path.home() is captured at import time, before any monkeypatching, so the real home is forbidden.
FORBIDDEN = [Path.home(), Path("/mnt/peripheralSSD/SteamLibrary"), REPO / "data"]


@pytest.fixture(scope="session", autouse=True)
def _session_isolation(tmp_path_factory: pytest.TempPathFactory):
    """Session-wide safety net under the per-test fixture.

    If a test undoes its monkeypatching (e.g. monkeypatch.undo()), the environment falls back to
    these scratch values instead of the real data folder, and the write guard stays active.
    """
    import os

    base = tmp_path_factory.mktemp("session")
    values = {
        "SAVER_DATA_DIR": str(base / "data"),
        "SAVER_CONFIG_DIR": str(base / "data"),
        "SAVER_STEAM_ROOTS": str(base / "steam"),
        "SAVER_TEST_FORBIDDEN": ":".join(map(str, FORBIDDEN)),
        "QT_QPA_PLATFORM": "offscreen",
    }
    saved = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    yield
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture(autouse=True)
def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(k, str(home / k.lower()))
    monkeypatch.setenv("SAVER_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SAVER_CONFIG_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SAVER_STEAM_ROOTS", str(tmp_path / "steam"))
    monkeypatch.setenv("SAVER_TEST_FORBIDDEN", ":".join(map(str, FORBIDDEN)))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")


class FakePlatform:
    """Platform double: `running` controls process detection; open_folder calls are recorded."""

    name = "fake"

    def __init__(self) -> None:
        self.running: set[str] = set()
        self.opened: list[Path] = []

    def default_steam_roots(self) -> list[Path]:
        return []

    def running_processes(self, names) -> list[tuple[int, str]]:
        wanted = {n.lower() for n in names}
        return [(1000 + i, n) for i, n in enumerate(sorted(self.running)) if n.lower() in wanted]

    def is_process_running(self, names) -> bool:
        return bool(self.running_processes(names))

    def open_folder(self, path: Path) -> None:
        self.opened.append(Path(path))


@pytest.fixture
def fake_platform() -> FakePlatform:
    return FakePlatform()

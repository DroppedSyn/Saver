"""Test isolation guard (§16.2): tests must never touch real user paths."""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
# Path.home() is captured at import time, before any monkeypatching, so the real home is forbidden.
FORBIDDEN = [Path.home(), Path("/mnt/peripheralSSD/SteamLibrary"), REPO / "data"]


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

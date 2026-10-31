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

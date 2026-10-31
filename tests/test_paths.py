from pathlib import Path

import pytest

from saver.core import paths
from saver.core.errors import ConfigError
from tests.conftest import REPO


def test_saver_home_wins(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "proj"
    home.mkdir()
    (home / "pyproject.toml").write_text("")
    monkeypatch.setenv("SAVER_HOME", str(home))
    assert paths.project_root() == home.resolve()
    assert paths.builtin_modules_dir() == home.resolve() / "modules"


def test_saver_home_without_pyproject_ignored(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SAVER_HOME", str(tmp_path))
    assert paths.project_root() == REPO


def test_walk_up_discovery(monkeypatch) -> None:
    monkeypatch.delenv("SAVER_HOME", raising=False)
    assert paths.project_root() == REPO


def test_failure_message(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("SAVER_HOME", raising=False)
    fake = tmp_path / "x" / "core" / "paths.py"
    monkeypatch.setattr(paths, "__file__", str(fake))
    with pytest.raises(ConfigError, match=r"start Saver via \./saver"):
        paths.project_root()


def test_data_dir_override(tmp_path: Path) -> None:
    root = paths.data_root()
    assert root == tmp_path / "data"
    assert root.is_dir()
    assert paths.ledger_path() == root / "ledger.json"
    assert paths.settings_path() == root / "settings.json"
    assert paths.backups_root() == root / "backups"
    assert paths.lock_path() == root / ".lock"


def test_data_root_default_is_project_data(tmp_path: Path, monkeypatch) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text("")
    monkeypatch.setenv("SAVER_HOME", str(proj))
    monkeypatch.delenv("SAVER_DATA_DIR")
    monkeypatch.delenv("SAVER_CONFIG_DIR")
    assert paths.data_root() == proj.resolve() / "data"
    assert (proj / "data").is_dir()
    assert paths.settings_path() == proj.resolve() / "data" / "settings.json"

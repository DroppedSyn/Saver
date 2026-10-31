"""Where things live (§5.3). Everything is project-local under <project>/data/."""

import os
from pathlib import Path

from saver.core.errors import ConfigError


def project_root() -> Path:
    """The Saver project folder (SAVER_HOME, else found by walking up from this file)."""
    env = os.environ.get("SAVER_HOME")
    if env and (Path(env) / "pyproject.toml").is_file():
        return Path(env).resolve()
    for d in Path(__file__).resolve().parents:
        if (d / "pyproject.toml").is_file() and (d / "installer.sh").is_file():
            return d
    raise ConfigError("Cannot locate the Saver project folder; start Saver via ./saver")


def data_root() -> Path:
    """The data folder (SAVER_DATA_DIR, else <project>/data). Created if missing."""
    env = os.environ.get("SAVER_DATA_DIR")
    root = Path(env) if env else project_root() / "data"
    if not root.is_dir():
        from saver.core.fsutil import guard_write

        guard_write(root)
        root.mkdir(parents=True, exist_ok=True)
    return root


def settings_path() -> Path:
    """settings.json (SAVER_CONFIG_DIR overrides its folder)."""
    env = os.environ.get("SAVER_CONFIG_DIR")
    return (Path(env) if env else data_root()) / "settings.json"


def ledger_path() -> Path:
    """The ledger file."""
    return data_root() / "ledger.json"


def backups_root() -> Path:
    """Root of the archive tree."""
    return data_root() / "backups"


def tmp_root() -> Path:
    """Snapshot staging area (cleaned at startup)."""
    return data_root() / "tmp"


def logs_root() -> Path:
    """Log folder."""
    return data_root() / "logs"


def lock_path() -> Path:
    """Single-instance lock file."""
    return data_root() / ".lock"


def ui_state_path() -> Path:
    """GUI state (geometry, splitters)."""
    return data_root() / "ui-state.ini"


def builtin_modules_dir() -> Path:
    """The drop-in modules folder."""
    return project_root() / "modules"

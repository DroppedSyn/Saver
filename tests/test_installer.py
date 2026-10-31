"""Slow end-to-end test of installer.sh and the ./saver launcher (§16.4)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import REPO

pytestmark = pytest.mark.slow

_IGNORE = shutil.ignore_patterns(
    ".venv", "data", ".git", "__pycache__", ".pytest_cache", ".ruff_cache", "*.egg-info"
)


def _run(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=900)


def test_installer_end_to_end(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    shutil.copytree(REPO, proj, ignore=_IGNORE)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONHOME")}
    # Keep the pip cache from the real home so the test doesn't re-download PySide6 every time.
    env.setdefault("PIP_CACHE_DIR", str(Path.home() / ".cache" / "pip"))

    r = _run([str(proj / "installer.sh"), "--no-dev"], proj, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Installed. Run:" in r.stdout
    assert (proj / "data").is_dir()

    r = _run([str(proj / "saver"), "--version"], elsewhere, env)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().startswith("saver ")

    shutil.rmtree(proj / ".venv")
    r = _run([str(proj / "saver"), "--version"], elsewhere, env)
    assert r.returncode == 1
    assert "Saver is not installed. Run:" in r.stderr
    assert "installer.sh" in r.stderr

    (proj / "data" / "marker").write_text("keep me")
    r = _run([str(proj / "installer.sh"), "--no-dev", "--recreate"], proj, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (proj / "data" / "marker").read_text() == "keep me"
    r = _run([str(proj / "saver"), "--version"], elsewhere, env)
    assert r.returncode == 0, r.stderr

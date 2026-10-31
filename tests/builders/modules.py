"""Helpers to stage fake module files into a tmp modules folder."""

import shutil
from pathlib import Path

FAKE_DIR = Path(__file__).parent / "fake_modules"


def stage_modules(dest: Path, *names: str) -> Path:
    """Copy fake modules (by stem, e.g. 'good', 'syntax_error') into dest; return dest."""
    dest.mkdir(parents=True, exist_ok=True)
    for name in names:
        src = FAKE_DIR / f"{name}.py"
        if not src.exists():
            src = FAKE_DIR / f"{name}.py.txt"
        shutil.copy(src, dest / f"{name}.py")
    return dest

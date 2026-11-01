"""Layering rules (§5.2), enforced by parsing imports with ast."""

import ast
from pathlib import Path

from tests.conftest import REPO

SRC = REPO / "src" / "saver"
MODULE_ALLOWED_SAVER = {"saver.module_api", "saver.es2"}


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if node.module == "saver":  # from saver import x  ->  saver.x
                names += [f"saver.{a.name}" for a in node.names]
            else:
                names.append(node.module)
    return names


def _no_qt_files() -> list[Path]:
    return [
        *sorted((SRC / "core").rglob("*.py")),
        SRC / "cli.py",
        SRC / "module_api.py",
        SRC / "es2.py",
        *sorted((SRC / "platform").rglob("*.py")),
        *sorted((REPO / "modules").glob("*.py")),
    ]


def test_no_qt_outside_ui() -> None:
    bad = [
        f"{p.relative_to(REPO)}: {n}"
        for p in _no_qt_files()
        if p.exists()
        for n in _imports(p)
        if n.split(".")[0] in ("PySide6", "shiboken6")
    ]
    assert bad == []


def test_modules_only_use_public_api() -> None:
    bad = []
    for p in sorted((REPO / "modules").glob("*.py")):
        for n in _imports(p):
            allowed = n in MODULE_ALLOWED_SAVER or any(
                n.startswith(a + ".") for a in MODULE_ALLOWED_SAVER
            )
            if n.split(".")[0] == "saver" and not allowed:
                bad.append(f"{p.name}: {n}")
    assert bad == []


def test_core_does_not_import_ui() -> None:
    bad = [
        f"{p.relative_to(REPO)}: {n}"
        for p in [*sorted((SRC / "core").rglob("*.py")), SRC / "cli.py"]
        for n in _imports(p)
        if n.startswith("saver.ui")
    ]
    assert bad == []


def test_checker_catches_violations(tmp_path: Path) -> None:
    p = tmp_path / "x.py"
    p.write_text("import PySide6.QtCore\nfrom saver.core import engine\nfrom saver import es2\n")
    assert _imports(p) == ["PySide6.QtCore", "saver.core", "saver.es2"]


UIKIT = REPO / "src" / "uikit"


def test_uikit_is_app_independent() -> None:
    """uikit imports only PySide6 + stdlib + itself, never Saver."""
    bad = [
        f"{p.relative_to(REPO)}: {n}"
        for p in sorted(UIKIT.rglob("*.py"))
        for n in _imports(p)
        if n.split(".")[0] == "saver"
    ]
    assert bad == []


def test_core_and_cli_do_not_use_uikit() -> None:
    bad = [
        f"{p.relative_to(REPO)}: {n}"
        for p in [
            *sorted((SRC / "core").rglob("*.py")),
            SRC / "cli.py",
            *sorted((SRC / "platform").rglob("*.py")),
        ]
        for n in _imports(p)
        if n.split(".")[0] == "uikit"
    ]
    assert bad == []


def test_uikit_tests_do_not_import_saver() -> None:
    bad = [
        f"{p.relative_to(REPO)}: {n}"
        for p in sorted((REPO / "tests" / "uikit").glob("*.py"))
        for n in _imports(p)
        if n.split(".")[0] in ("saver", "tests") and not n.startswith("tests.uikit")
    ]
    assert bad == []

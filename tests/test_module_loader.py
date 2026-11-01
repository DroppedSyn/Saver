import sys
from pathlib import Path

import pytest

from saver.core.module_loader import MODULE_PREFIX, load_modules, unload_all
from tests.builders.modules import stage_modules


@pytest.fixture(autouse=True)
def _clean_sys_modules():
    yield
    unload_all()


def _errors(report) -> dict[str, str]:
    return {p.name: msg for p, msg in report.errors}


def test_good_module(tmp_path: Path) -> None:
    d = stage_modules(tmp_path / "mods", "good")
    r = load_modules([d])
    assert r.errors == []
    lm = r.modules["good_game"]
    assert lm.source == d / "good.py"
    assert lm.module.display_name == "Good Game"
    assert any(n.startswith(MODULE_PREFIX) and n.endswith("_good") for n in sys.modules)


def test_bad_modules_never_raise(tmp_path: Path) -> None:
    d = stage_modules(
        tmp_path / "mods", "good", "syntax_error", "wrong_api", "bad_slug", "no_class"
    )
    r = load_modules([d])
    assert set(r.modules) == {"good_game"}
    e = _errors(r)
    assert e["syntax_error.py"].startswith("import failed: SyntaxError:")
    assert "api_version 999 not supported (1, 2)" in e["wrong_api.py"]
    assert "invalid id 'Bad Slug!'" in e["bad_slug.py"]
    assert e["no_class.py"] == "no GameModule subclass found"
    assert not any(n.endswith("_syntax_error") for n in sys.modules)


def test_duplicate_id_first_wins(tmp_path: Path) -> None:
    d = stage_modules(tmp_path / "mods", "dup_id_a", "dup_id_b")
    r = load_modules([d])
    assert r.modules["dup"].source.name == "dup_id_a.py"
    assert (
        _errors(r)["dup_id_b.py"] == f"duplicate id dup (already loaded from {d / 'dup_id_a.py'})"
    )


def test_duplicate_across_dirs_and_missing_dir(tmp_path: Path) -> None:
    a = stage_modules(tmp_path / "a", "good")
    b = stage_modules(tmp_path / "b", "good")
    r = load_modules([a, tmp_path / "missing", b])
    assert r.modules["good_game"].source == a / "good.py"
    assert "duplicate id good_game" in _errors(r)["good.py"]


def test_underscore_and_dot_files_skipped(tmp_path: Path) -> None:
    d = stage_modules(tmp_path / "mods", "good")
    (d / "_helper.py").write_text("raise SystemExit('should not load')\n")
    (d / ".hidden.py").write_text("raise SystemExit('should not load')\n")
    (d / "notes.txt").write_text("x")
    r = load_modules([d])
    assert r.errors == [] and set(r.modules) == {"good_game"}


def test_import_time_exception_and_systemexit(tmp_path: Path) -> None:
    d = tmp_path / "mods"
    d.mkdir()
    (d / "boom.py").write_text("raise RuntimeError('kaboom')\n")
    (d / "exits.py").write_text("raise SystemExit(3)\n")
    r = load_modules([d])
    e = _errors(r)
    assert e["boom.py"] == "import failed: RuntimeError: kaboom"
    assert e["exits.py"].startswith("import failed: SystemExit")


def test_reload_picks_up_edits_and_removals(tmp_path: Path) -> None:
    d = stage_modules(tmp_path / "mods", "good", "wrong_api")
    assert load_modules([d]).modules["good_game"].module.version == "1.0.0"
    p = d / "good.py"
    p.write_text(p.read_text().replace('version = "1.0.0"', 'version = "2.0.0"'))
    unload_all()
    assert load_modules([d]).modules["good_game"].module.version == "2.0.0"
    p.unlink()
    unload_all()
    r = load_modules([d])
    assert "good_game" not in r.modules
    assert not any(n.endswith("_good") for n in sys.modules)


def test_template_module_loads(tmp_path: Path) -> None:
    """modules/_TEMPLATE.py.txt, copied to .py, must load and locate cleanly."""
    from tests.conftest import REPO

    d = tmp_path / "mods"
    d.mkdir()
    (d / "my_game.py").write_text((REPO / "modules" / "_TEMPLATE.py.txt").read_text())
    r = load_modules([d])
    assert r.errors == []
    mod = r.modules["my_game"].module

    class Ctx:
        log = None

        def override_save_dir(self, mid):
            return tmp_path / "save"

        def proton_user_dir(self, app_id):
            return None

    (tmp_path / "save").mkdir()
    (tmp_path / "save" / "savegame.dat").write_bytes(b"x" * 10)
    [loc] = mod.locate(Ctx())
    assert loc.path == tmp_path / "save"
    assert mod.extract_metadata(loc.path, Ctx())["save_size"].display == "10 bytes"
    assert mod.validate(loc.path, Ctx()) == []


def test_template_is_not_loaded_from_modules_dir() -> None:
    from tests.conftest import REPO

    r = load_modules([REPO / "modules"])
    assert set(r.modules) == {"my_summer_car"} and r.errors == []

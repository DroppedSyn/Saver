"""The README's examples must keep working."""

import re
from pathlib import Path

from saver.core.module_loader import load_modules, unload_all
from tests.conftest import REPO


def _python_blocks(text: str) -> list[str]:
    return re.findall(r"```python\n(.*?)```", text, re.S)


def test_readme_example_module_loads(tmp_path: Path) -> None:
    blocks = [b for b in _python_blocks((REPO / "README.md").read_text()) if "GameModule" in b]
    assert len(blocks) == 1
    d = tmp_path / "mods"
    d.mkdir()
    (d / "my_game.py").write_text(blocks[0])
    try:
        r = load_modules([d])
        assert r.errors == []
        mod = r.modules["my_game"].module

        class Ctx:
            log = None

            def override_save_dir(self, mid):
                return None

            def proton_user_dir(self, app_id):
                return tmp_path / "steamuser"

        [loc] = mod.locate(Ctx())
        assert loc.path == tmp_path / "steamuser/AppData/LocalLow/Studio/My Game"
        loc.path.mkdir(parents=True)
        (loc.path / "savegame.dat").write_bytes(b"12345")
        assert mod.extract_metadata(loc.path, Ctx())["save_size"].value == 5
    finally:
        unload_all()


def test_readme_mentions_every_cli_command() -> None:
    from saver.cli import COMMANDS

    readme = (REPO / "README.md").read_text()
    missing = [
        c
        for c in COMMANDS
        if f"./saver [-v] {c}" not in readme and f"| {c} BACKUP_ID" not in readme
    ]
    assert missing == []


AGENTS = REPO / "AGENTS.md"


def test_agents_md_paths_exist() -> None:
    """Every repo path AGENTS.md mentions (in backticks) must exist."""
    text = AGENTS.read_text()
    roots = ("src/", "modules/", "tests/", "docs/")
    paths = set()
    for token in re.findall(r"`([^`\s]+)`", text):
        token = token.split("::")[0].rstrip(".,:;)")
        if token.startswith(roots) and not any(c in token for c in "<>*…"):
            paths.add(token)
    assert len(paths) > 20
    missing = sorted(p for p in paths if not (REPO / p).exists())
    assert missing == []


def test_agents_md_module_test_sample_passes(tmp_path: Path) -> None:
    """The sample test in AGENTS.md §7.3 must pass against the module template."""
    import types

    blocks = _python_blocks(AGENTS.read_text())
    sample = next(b for b in blocks if "def test_locate_via_proton" in b)
    (tmp_path / "modules").mkdir()
    (tmp_path / "modules" / "my_game.py").write_text(
        (REPO / "modules" / "_TEMPLATE.py.txt").read_text()
    )
    fake_pytest = types.SimpleNamespace(fixture=lambda f: f)
    code = sample.replace("import pytest\n", "").replace(
        "from tests.conftest import REPO", "REPO = __repo__"
    )
    ns: dict = {"pytest": fake_pytest, "__repo__": tmp_path}
    exec(compile(code, "AGENTS.md§7.3", "exec"), ns)
    tests = [n for n in ns if n.startswith("test_")]
    assert len(tests) >= 4
    for i, name in enumerate(tests):
        gen = ns["mod"]()
        mod = next(gen)
        try:
            work = tmp_path / f"t{i}"
            work.mkdir()
            ns[name](mod, work)
        finally:
            gen.close()

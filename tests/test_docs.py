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

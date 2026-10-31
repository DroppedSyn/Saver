import re

import saver


def test_version_format() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", saver.__version__)


def test_cli_version(capsys) -> None:
    from saver.cli import main

    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"saver {saver.__version__}"


def test_cli_help(capsys) -> None:
    from saver.cli import main

    assert main(["--help"]) == 0
    assert "usage: saver" in capsys.readouterr().out

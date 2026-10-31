import sys

import saver.__main__ as entry


def test_refuses_outside_venv(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    assert entry.main([]) == 1
    assert "Saver must run from its venv" in capsys.readouterr().err


def test_dispatches_to_cli_in_venv(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "prefix", "/some/venv")
    monkeypatch.setattr(sys, "base_prefix", "/usr")
    assert entry.main(["--version"]) == 0
    assert capsys.readouterr().out.startswith("saver ")

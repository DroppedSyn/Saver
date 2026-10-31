"""Entry point for ``python -m saver`` (invoked by the ``./saver`` launcher)."""

import sys


def _in_venv() -> bool:
    return sys.prefix != sys.base_prefix


def main(argv: list[str] | None = None) -> int:
    """Dispatch to the GUI (no args) or the CLI (any args)."""
    argv = sys.argv[1:] if argv is None else argv
    if not _in_venv():
        print(
            "Saver must run from its venv. Use ./saver (run ./installer.sh first).",
            file=sys.stderr,
        )
        return 1
    if not argv:
        from saver.ui.app import run_gui  # lazy: the CLI never imports Qt

        return run_gui()
    from saver.cli import main as cli_main

    return cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())

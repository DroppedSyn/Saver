"""Command-line interface (stub for P00; full command set arrives in P10)."""

import argparse

from saver import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(
        prog="saver",
        description="Modular game-save backup tool. Run without arguments for the GUI.",
    )
    parser.add_argument("--version", action="version", version=f"saver {__version__}")
    return parser


def main(argv: list[str]) -> int:
    """Run the CLI and return an exit code (never calls sys.exit itself)."""
    parser = build_parser()
    try:
        parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits on --help/--version/errors
        return int(exc.code or 0)
    parser.print_help()
    return 0

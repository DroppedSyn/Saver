# Saver

A modular game-save backup tool (Python + Qt). The core handles storage, the ledger, retention and
backup/restore. Game support comes from drop-in modules in `modules/`. The first module supports
**My Summer Car** under Proton on Linux.

## Install

```sh
./installer.sh
```

This creates a project-local virtual environment in `.venv/` and installs Saver into it. It never
installs system packages. Useful flags: `--recreate` (rebuild the venv; never touches `data/`),
`--check` (run the test suite afterwards), `--desktop` (add a launcher entry), `--help`.

## Run

```sh
./saver            # GUI
./saver --help     # CLI
```

`./saver` works from any directory and needs no venv activation.

## Rules

- **Always use the venv.** Run things through `./saver` or `.venv/bin/python`, `.venv/bin/pytest`,
  `.venv/bin/ruff`. Never use the system `pip`, `pip install --user` or `sudo pip` for this project.
- **Never run `git clean -x` or `git clean -X`.** Your backups, ledger and settings live in the
  gitignored `data/` folder, and those commands would delete them permanently.

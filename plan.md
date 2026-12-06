# Saver: Implementation Plan

> **Audience:** coding agents implementing Saver phase by phase.
> **Source brief:** `prototype.md`. **Status tracking:** §17 (phase/task checklist) and §18 (notes log).
> This document is the contract. If reality contradicts it, **stop**, add the discrepancy to §18, and ask
> the human before diverging. Where something below is marked *(verified)*, it was observed on the host
> machine on 2026-10-31. Treat everything else as a design decision, not a fact about the world.

---

## Table of contents
0. Agent operating manual
1. Product summary and glossary
2. Verified host facts
3. Tech stack, `pyproject.toml`, tooling
4. `installer.sh` and the `./saver` launcher
5. Architecture: layout, layering, paths, logging, errors
6. Data model and `ledger.json`
7. Settings
8. Archive format (storage)
9. Platform layer and Steam/Proton discovery
10. Module API and loader
11. Core service (engine): every operation step by step
12. Retention and starring
13. My Summer Car module (incl. the ES2 format)
14. CLI
15. GUI (PySide6)
16. Test strategy
17. **Phases, tasks, acceptance, and 🧑 user test gates**
18. Notes log / open issues

---

## 0. Agent operating manual

### 0.1 Hard rules (violating any of these is a failed phase)
1. **Venv only. Always.** Use `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`, or `./saver`. Never use the
   system `python3`/`pip` for project work, never `pip install --user`, and never `sudo pip`. If `.venv/` is
   missing or broken, run `./installer.sh` (or `./installer.sh --recreate`). The only allowed use of the
   system interpreter is inside `installer.sh` to *create* the venv.
2. **Git for everything.** The repo root is `project_saver/`. Each phase gets its own branch,
   `phase-<NN>-<slug>` (e.g. `phase-03-storage`), created from an up-to-date `main`. Commit small logical
   steps using Conventional Commits (`feat(ledger): atomic save`, `test(storage): traversal rejection`,
   `fix(...)`, `docs(...)`, `chore(...)`). When the phase's Definition of Done (§0.3) is met, merge into
   `main` with `git merge --no-ff`. **Gate phases merge only after the user passes the gate** (§0.4). Never
   push or add remotes unless the user asks. Never rewrite history on `main`.
3. **Never commit ignored files** (venv, `data/`, test output, logs). Never use `git add -f`. Use
   `git add <paths>` or `git add -A` only after checking `git status`.
4. **Never run `git clean -x` or `git clean -X`.** The user's real backups live in the gitignored `data/`
   folder. Plain `git clean -fd` (without `-x`) is allowed.
5. **The user's real data is sacred.**
   - The real My Summer Car save dir (§2) may be **read only**. Agents never write, restore into, or delete
     from it.
   - The repo's real `data/` folder is **never** touched by agents. For any manual or real-data check, set
     `SAVER_DATA_DIR` to a scratch dir outside the repo, e.g.
     `SAVER_DATA_DIR=/tmp/saver-agent-check ./saver backup my_summer_car`.
   - Real restores are only ever performed **by the user** during a gate.
6. **Tests never touch real paths.** The autouse isolation guard (§16.2) enforces this. Never weaken it.
7. **Keep `saver/core/` and `saver/cli.py` free of Qt imports.** The GUI is a thin layer over
   `SaverService`.
8. **Dependencies:** runtime is `PySide6` only. Dev is `pytest`, `pytest-qt`, `ruff`. Anything else needs a
   §18 note with a reason *before* you add it.
9. **This plan is append-only for agents.** You may tick checkboxes in §17, fill in gate results, and append
   to §18. Ask before changing anything else.
10. **Don't skip ahead.** Don't start a phase until its dependencies are merged and any preceding gate has
    passed.

### 0.2 Per-phase workflow
```
1. git switch main && git pull --ff-only (if a remote exists) && git switch -c phase-NN-slug
2. Re-read the phase in §17 plus every section it references.
3. Implement task by task. After each task: .venv/bin/ruff format . && .venv/bin/ruff check . && .venv/bin/pytest
4. Commit per task (or smaller). Tick the task's checkbox in §17 in the same commit.
5. Run the phase's "Verify" commands verbatim and paste the output summary into the final commit message body.
6. Non-gate phase → merge --no-ff into main. Gate phase → follow §0.4.
7. Report to the user: what was done, test count, anything appended to §18.
```

### 0.3 Definition of Done (every phase)
- `.venv/bin/ruff format --check .` and `.venv/bin/ruff check .` are clean.
- `.venv/bin/pytest` is green (default selection; `slow` tests too if the phase says so).
- Every acceptance bullet of the phase is demonstrably met.
- New public functions have type hints and a one-line docstring. There are no `print` calls in `core/`
  (use logging).
- §17 checkboxes are ticked and any surprises are recorded in §18.

### 0.4 🧑 User test gate protocol
Some phases end in a **USER TEST GATE**. At a gate:
1. The agent finishes the phase to DoD on its branch (not merged).
2. The agent creates `docs/testing/GATE-<letter>.md` from the gate's script in §17. It's a table with
   **Step**, **Action**, **Expected**, **Result (pass/fail/notes)**. Leave the Result column blank. Commit it.
3. The agent **stops** and tells the user: "Gate <X> is ready: see `docs/testing/GATE-<X>.md`. Please run it and
   tell me the results." No further phases start.
4. When the user reports back, the agent records the results in that file. For each failure, the agent adds a
   `fix:` commit on the same branch, then asks the user to re-test the failed steps.
5. When the user explicitly says the gate passed, the agent marks it passed in §17 with the date, merges the
   branch, and continues.

---

## 1. Product summary and glossary

A desktop app (Python + Qt) that backs up and restores game saves. A **core** owns storage, the ledger,
retention, and the backup/restore logic. **Game modules** are drop-in Python files that tell the core where a
game's saves live, which files matter, and what metadata can be extracted. The first module supports **My
Summer Car** (Steam app id `516750`) under Proton on Linux.

### 1.1 In scope (v1)
- **Manual** backups only, each with an optional label, notes, and a ★ star. No automatic or scheduled
  backups.
- Restore any backup, choosing files individually. Before overwriting, show the checkbox **"Backup current
  save, which will be overwritten?"**, checked by default.
- A single big `ledger.json` holding all metadata. Payloads are compressed archives in a module-agnostic
  folder tree.
- **Retention:** keep the newest 10 *unstarred* backups per save location. Older ones are **marked** and
  auto-deleted 60 days after being marked. The user is warned while any are marked.
- **Starred** backups are kept forever, never count toward the 10, and can only be removed by a deliberate
  manual delete.
- Modules are loaded from drop-in `.py` files in `modules/` at startup. There is also a **Reload modules**
  button in Settings.
- **Portable:** the venv, settings, ledger, backups and logs all live inside the project folder.
  `./installer.sh` installs, and `./saver` runs (GUI with no args, CLI with args).
- Linux + Proton only.

### 1.2 Out of scope (v1). Design so these can be added, but don't build them.
Windows/macOS (v2: keep OS code behind `saver/platform/`, always use `pathlib`); auto backups; file
watching; Steam Cloud API integration; backup diffing; MSCLoader mod-save folders; cloud sync; i18n.

### 1.3 Glossary
| Term | Meaning |
|---|---|
| **Module** | A `GameModule` subclass in a `.py` file under `modules/`. Identified by `module_id` (slug). |
| **Location** | One concrete save directory a module found (`location_id`, e.g. `default`). Retention scope = (module, location). |
| **Backup** | One archive plus one ledger record. `kind` is `manual` or `pre_restore`. |
| **Pre-restore backup** | A backup created automatically right before a restore overwrites files (when the checkbox is ticked). |
| **Marked** | Retention state of a backup beyond the newest N. It carries a `delete_after` date. |
| **Purge** | Retention-driven deletion of a marked backup whose `delete_after` has passed. |
| **Starred** | User flag meaning "keep forever". Exempt from retention. |
| **Data root** | `<project>/data/`, where settings, the ledger, archives and logs live. |
| **Gate** | A phase end where the user must test before work continues (§0.4). |

---

## 2. Verified host facts (2026-10-31)

| Fact | Value |
|---|---|
| OS / desktop | CachyOS (Arch), KDE Plasma on **Wayland**, user shell is **fish** |
| Python | `/usr/bin/python3` = **3.14.8**. `ensurepip` is present (pip 26.2.1). There is **no** system `pip` module. `uv` is **not** installed. |
| Stdlib zstd | `tarfile.TarFile.OPEN_METH` includes `'zst'`. `TarFile.zstopen(name, mode, fileobj=None, level=None, options=None, zstd_dict=None)`. Levels are valid up to 22. |
| PySide6 | Latest is 6.12.0. Wheels are `cp310-abi3-manylinux_2_34_x86_64`, so they work on 3.14. |
| Qt platform deps | `xcb-util-cursor` installed. On Wayland, Qt uses its bundled wayland plugin. |
| Steam roots | `~/.local/share/Steam` (real). `~/.steam/steam` exists (symlink/alias, so dedupe by `resolve()`). No Flatpak Steam. |
| `libraryfolders.vdf` | `~/.local/share/Steam/steamapps/libraryfolders.vdf` lists libraries `"0"` `~/.local/share/Steam`, `"1"` `/run/media/al/5367c199-…/SteamLibrary`, `"2"` `/mnt/peripheralSSD/SteamLibrary`. Each has `"path"` and an `"apps"` map of appid to size. |
| MSC install | `/mnt/peripheralSSD/SteamLibrary/steamapps/appmanifest_516750.acf` (`"installdir" "My Summer Car"`, `"buildid" "20171487"`) |
| MSC prefix | `/mnt/peripheralSSD/SteamLibrary/steamapps/compatdata/516750/pfx/drive_c/users/steamuser` |
| **MSC save dir** | `<prefix>/AppData/LocalLow/Amistech/My Summer Car/` |
| Save dir contents | `defaultES2File.txt` 64,194 B · `items.txt` 10,705 B · `meshsave.txt` 1,712,205 B · `graveyard.txt` 187 B · `trophies.txt` 182 B · `options.txt` 1,540 B · `steam_autocloud.vdf` 51 B. Total ≈ 1.8 MB. |
| Game process | Executable `mysummercar.exe` (in `steamapps/common/My Summer Car/`) |
| Opener | `/usr/bin/xdg-open` and `kioclient` are available |

---

## 3. Tech stack, `pyproject.toml`, tooling

| Concern | Choice |
|---|---|
| Language | Python **≥ 3.14** (needed for stdlib zstd). Annotations are deferred by default in 3.14, so no `from __future__` is needed. |
| GUI | **PySide6 ≥ 6.10, < 7** |
| Compression | stdlib `tarfile` + `compression.zstd` (mode `w:zst`) |
| Tests | `pytest ≥ 8`, `pytest-qt ≥ 4.4` (GUI tests, offscreen) |
| Lint/format | `ruff` (lint + format) |
| Build backend | `hatchling`, `src/` layout, editable install into `.venv` |

**`pyproject.toml`** (create exactly this in P0, then adjust only with a §18 note):
```toml
[build-system]
requires = ["hatchling>=1.25"]
build-backend = "hatchling.build"

[project]
name = "saver"
dynamic = ["version"]
description = "Modular game-save backup tool"
requires-python = ">=3.14"
dependencies = ["PySide6>=6.10,<7"]

[project.optional-dependencies]
dev = ["pytest>=8", "pytest-qt>=4.4", "ruff>=0.7"]

# Deliberately NO [project.scripts]: ./saver is the only entry point (§4).

[tool.hatch.version]
path = "src/saver/__init__.py"

[tool.hatch.build.targets.wheel]
packages = ["src/saver"]

[tool.ruff]
line-length = 100
target-version = "py314"
extend-exclude = ["data", ".venv"]

[tool.ruff.lint]
select = ["E", "F", "W", "I", "UP", "B", "SIM", "PTH", "RUF", "ERA"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers -m 'not slow'"
markers = [
  "slow: long-running (installer). Run explicitly with -m slow",
  "gui: needs Qt (runs offscreen)",
]
```
`src/saver/__init__.py` contains `__version__ = "0.1.0"`.

**Version policy:** bump the patch version on every merged phase from P10 on. Every module has its own
`version`.

---

## 4. `installer.sh` and the `./saver` launcher

Both live at the repo root, are committed, are executable (`git update-index --chmod=+x`), and use `bash`.
Both work from any cwd and when invoked from fish.

### 4.1 `installer.sh`: behavior specification
```
Usage: ./installer.sh [--recreate] [--no-dev] [--check] [--desktop] [--uninstall-desktop] [-h|--help]
  (no flags)           create .venv if missing, install/upgrade deps (incl. dev), create data/, smoke-test
  --recreate           delete .venv first (NEVER touches data/)
  --no-dev             install runtime deps only
  --check              after install, run .venv/bin/pytest -q
  --desktop            also write ~/.local/share/applications/saver.desktop
  --uninstall-desktop  remove that desktop file and exit
```
Steps, in order:
1. `set -euo pipefail`. `HERE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"; cd "$HERE"`.
2. Sanity: refuse to run as root (`[[ $EUID -eq 0 ]]` → error "run as your normal user"). Refuse unless both
   `pyproject.toml` and `saver` exist in `$HERE`.
3. **Pick Python:** try, in order, `$SAVER_PYTHON`, `python3.14`, `python3`. Accept the first where
   `"$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,14) else 1)'` succeeds and
   `"$c" -c 'import ensurepip, venv'` succeeds. If none, print:
   `Python >= 3.14 with venv/ensurepip is required. On Arch/CachyOS: sudo pacman -S python` and exit 1.
   **Never** install system packages.
4. `--recreate` → `rm -rf -- "$HERE/.venv"`. Guard: the path must end in `/.venv` and be inside `$HERE`.
5. If `.venv/bin/python` doesn't exist → `"$PY" -m venv "$HERE/.venv"`. If it exists but
   `.venv/bin/python -c 'import sys'` fails (broken venv, e.g. a Python upgrade) → print
   "venv is broken; re-run with --recreate" and exit 1.
6. `.venv/bin/python -m pip install --upgrade pip`. Then `.venv/bin/python -m pip install -e ".[dev]"`, or
   `-e .` with `--no-dev`.
7. `mkdir -p "$HERE/data"`.
8. Smoke test:
   `.venv/bin/python -c 'import PySide6.QtWidgets, saver; print("saver", saver.__version__, "PySide6", PySide6.__version__)'`.
   On failure, print the output plus the hint "Qt failed to import; see the error above" and exit 1.
9. `--check` → `.venv/bin/pytest -q` (exit with its code).
10. `--desktop` → write `~/.local/share/applications/saver.desktop`:
    ```
    [Desktop Entry]
    Type=Application
    Name=Saver
    Comment=Game save backups
    Exec=<HERE>/saver
    Icon=document-save
    Terminal=false
    Categories=Utility;
    ```
    Then `update-desktop-database ~/.local/share/applications 2>/dev/null || true`. This is the **only**
    write outside the repo, and only when the flag is given.
11. Print `Installed. Run: <HERE>/saver` (plus `./saver --help` for the CLI).

Style: one `log()` helper with a `[saver-install]` prefix, `die()` for errors, functions per step,
`shellcheck`-clean (run it if available; it's optional).

### 4.2 `./saver`: the launcher (create exactly this)
```bash
#!/usr/bin/env bash
# Saver launcher: runs the app from the project venv. No activation needed.
set -euo pipefail
HERE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
PY="$HERE/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Saver is not installed. Run: $HERE/installer.sh" >&2
  exit 1
fi
export SAVER_HOME="$HERE"
exec "$PY" -m saver "$@"
```

### 4.3 Venv guard (`src/saver/__main__.py`)
```python
def _in_venv() -> bool:
    return sys.prefix != sys.base_prefix

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not _in_venv():
        print("Saver must run from its venv. Use ./saver (run ./installer.sh first).", file=sys.stderr)
        return 1
    if not argv:
        from saver.ui.app import run_gui        # lazy: the CLI never imports Qt
        return run_gui()
    from saver.cli import main as cli_main
    return cli_main(argv)

if __name__ == "__main__":
    raise SystemExit(main())
```

---

## 5. Architecture

### 5.1 Repository layout (final state)
```
project_saver/
├── installer.sh                 # §4.1
├── saver                        # §4.2 launcher
├── pyproject.toml               # §3
├── README.md
├── prototype.md                 # original brief (keep)
├── plan.md                      # this file
├── .gitignore
├── docs/
│   └── testing/GATE-*.md        # gate scripts and results (§0.4)
├── modules/                     # DROP-IN GAME MODULES (committed). Loaded by file path.
│   └── my_summer_car.py
├── src/saver/
│   ├── __init__.py              # __version__
│   ├── __main__.py              # §4.3
│   ├── cli.py                   # §14
│   ├── module_api.py            # §10.1: the ONLY thing modules import (stable surface)
│   ├── core/
│   │   ├── errors.py            # §5.6
│   │   ├── clock.py             # Clock protocol, SystemClock, FrozenClock (tests)
│   │   ├── fsutil.py            # atomic_write_bytes/json, fsync_dir, sha256_file, path guard
│   │   ├── paths.py             # project_root(), data_root(), settings_path(), etc.
│   │   ├── logging_setup.py     # §5.5
│   │   ├── settings.py          # §7
│   │   ├── models.py            # §6 dataclasses + (de)serialization
│   │   ├── ledger.py            # §6.4–6.6
│   │   ├── storage.py           # §8
│   │   ├── resolve.py           # FileSpec → concrete files (§10.3)
│   │   ├── module_loader.py     # §10.4
│   │   ├── retention.py         # §12, pure functions
│   │   ├── lock.py              # single-instance flock (§5.4)
│   │   └── engine.py            # SaverService (§11)
│   ├── platform/
│   │   ├── __init__.py          # get_platform()
│   │   ├── base.py              # Platform protocol
│   │   ├── linux.py             # LinuxPlatform
│   │   ├── vdf.py               # KeyValues text parser
│   │   └── steam.py             # library discovery, Proton prefix resolution
│   ├── es2.py                   # tolerant Easy Save 2 reader (§13.4). Shared helper modules may import it.
│   └── ui/
│       ├── app.py               # run_gui(): bootstrap
│       ├── main_window.py
│       ├── game_list.py         # left pane model and view
│       ├── backup_table.py      # table model, proxy, star delegate
│       ├── details_pane.py
│       ├── banner.py
│       ├── dialogs/
│       │   ├── backup_dialog.py
│       │   ├── restore_dialog.py
│       │   ├── delete_dialog.py
│       │   └── settings_dialog.py
│       ├── workers.py           # QRunnable + signals
│       └── formatting.py        # sizes, dates, durations (pure, unit-tested)
└── tests/
    ├── conftest.py              # §16.2 isolation guard, fixtures
    ├── builders/                # fake_steam.py, es2_builder.py, fake_modules/
    └── test_*.py
```
**Why `modules/` sits at the repo root:** it's a real drop-in folder you can find in a file manager, and
it stays separate from the package internals. Modules import only `saver.module_api` (and `saver.es2`
where useful) plus the stdlib.

### 5.2 Layering (enforced by review and by a test that greps imports)
```
ui  ──►  core.engine.SaverService  ──►  core.* , platform.* , module_loader ──► modules/*.py
cli ──►  core.engine.SaverService
modules/*.py ──► saver.module_api , saver.es2 , stdlib     (never core.*, never ui)
```
`tests/test_layering.py`: parse every file under `src/saver/core`, `src/saver/cli.py` and `modules/` with
`ast`, and fail on any `PySide6` import, or on any `saver.core` import from `modules/`.

### 5.3 Paths (`core/paths.py`)
```python
def project_root() -> Path
    # 1) env SAVER_HOME (set by ./saver) if it contains pyproject.toml
    # 2) walk up from Path(__file__).resolve() to the first dir containing pyproject.toml AND installer.sh
    # 3) else raise ConfigError("Cannot locate the Saver project folder; start Saver via ./saver")
def data_root() -> Path          # env SAVER_DATA_DIR if set, else project_root()/"data". mkdir(parents=True, exist_ok=True)
def settings_path() -> Path      # env SAVER_CONFIG_DIR/"settings.json" if set, else data_root()/"settings.json"
def ledger_path() -> Path        # data_root()/"ledger.json"
def backups_root() -> Path       # data_root()/"backups"
def tmp_root() -> Path           # data_root()/"tmp"   (snapshot staging; cleaned at startup)
def logs_root() -> Path          # data_root()/"logs"
def lock_path() -> Path          # data_root()/".lock"
def ui_state_path() -> Path      # data_root()/"ui-state.ini"
def builtin_modules_dir() -> Path  # project_root()/"modules"
```
The data root is fixed at `<project>/data/`. **There is no `data_root` setting**: the settings file itself
lives in the data root, so such a setting would be circular. `SAVER_DATA_DIR` exists for tests and agent
checks only.

### 5.4 Concurrency
- **Single instance:** `core/lock.py` `InstanceLock(path)` uses `fcntl.flock(fd, LOCK_EX | LOCK_NB)` and writes
  the PID plus `gui`/`cli` into the file for diagnostics. If the lock is held → `LockHeldError(holder_info)`.
  The GUI holds it for its lifetime. The CLI holds it for one command. (So a CLI command while the GUI is
  open exits with code 3 and the message "Saver GUI is running (pid N); close it or use the GUI".)
- **Within the process:** `SaverService` guards every mutating method with one `threading.RLock`. It also
  exposes `busy: bool` (true while a mutating op is running) so the UI can disable actions and refuse a
  module reload.
- **UI thread:** every service call that touches the disk heavily (backup, restore, delete, integrity,
  reload) runs in a `QRunnable` (§15.8). Cheap reads (`backups()`, `is_game_running()`) may run on the UI
  thread.

### 5.5 Logging (`core/logging_setup.py`)
- `setup_logging(verbose: bool, to_stderr: bool)`: root logger `saver`, `RotatingFileHandler(logs_root()/"saver.log", maxBytes=1_000_000, backupCount=3)`,
  format `%(asctime)s %(levelname)s %(name)s: %(message)s`. Level INFO (DEBUG if verbose). The CLI adds a
  stderr handler (WARNING, or DEBUG with `-v`).
- Every mutating operation logs one INFO line on start and one on finish (with id, duration, sizes).
- Never log file *contents*. Paths are fine.

### 5.6 Errors (`core/errors.py`)
```python
class SaverError(Exception):
    """Base. Carries a user-presentable message and optional hint."""
    def __init__(self, message: str, *, hint: str | None = None): ...
class ConfigError(SaverError): ...
class LockHeldError(SaverError): ...
class LedgerError(SaverError): ...            # unreadable/invalid ledger
class LedgerRecoveredWarning(Warning): ...    # loaded from .bak (surfaced, not raised)
class StorageError(SaverError): ...
class IntegrityError(StorageError): ...       # sha mismatch, missing member, unsafe member
class ModuleNotLoadedError(SaverError): ...
class LocationNotFoundError(SaverError): ...
class MissingRequiredFilesError(SaverError): ...   # .missing: list[str]
class SaveChangingError(SaverError): ...      # source kept changing during snapshot
class GameRunningError(SaverError): ...
class BackupNotFoundError(SaverError): ...
class DuplicateBackupError(SaverError): ...   # .existing_id
class StarredBackupError(SaverError): ...     # delete without force
class RestoreError(SaverError): ...           # .replaced: list[str], .pre_restore_id: str | None
```
The UI and CLI show `message`, plus `hint` when present. Unexpected exceptions get logged with a traceback,
and the UI shows "Unexpected error, see data/logs/saver.log".

---

## 6. Data model and `ledger.json`

### 6.1 Dataclasses (`core/models.py`, all `@dataclass(slots=True)`)
```python
class BackupKind(StrEnum):    MANUAL = "manual"; PRE_RESTORE = "pre_restore"
class RetentionState(StrEnum): ACTIVE = "active"; MARKED = "marked"
class EventType(StrEnum): BACKUP="backup"; RESTORE="restore"; DELETE="delete"; MARK="mark"; UNMARK="unmark"
                          PURGE="purge"; STAR="star"; UNSTAR="unstar"; EDIT="edit"; INTEGRITY="integrity"; ADOPT="adopt"

@dataclass
class FileEntry:
    path: str            # POSIX relative path inside the save dir
    size: int
    sha256: str          # hex
    mtime: str           # ISO-8601 UTC "Z" (source file mtime at snapshot)
    role: str            # from FileSpec
    restore_default: bool

@dataclass
class Retention:
    state: RetentionState = ACTIVE
    marked_at: str | None = None
    delete_after: str | None = None

@dataclass
class BackupRecord:
    id: str; module_id: str; module_version: str; location_id: str; location_path: str
    kind: BackupKind; pre_restore_for: str | None
    label: str; notes: str
    created_at: str; source_newest_mtime: str | None
    host: str; app_version: str
    archive: str                     # POSIX path relative to data root
    archive_size: int; total_size: int; file_count: int
    content_hash: str                # "sha256:<hex>" (§6.3)
    files: list[FileEntry]
    game_meta: dict[str, dict]       # key -> {"label","value","display"}
    meta_errors: list[str]
    starred: bool = False
    starred_at: str | None = None
    retention: Retention = field(default_factory=Retention)
    extra: dict = field(default_factory=dict)   # unknown keys, preserved on round-trip

@dataclass
class Event:
    ts: str; type: EventType; backup_id: str | None; details: dict
```
Each record has `to_dict()` / `from_dict(d)`. `from_dict` pops known keys and puts the remainder in
`extra`. `to_dict` merges `extra` back. The same applies at the top level of the ledger.

### 6.2 IDs and timestamps
- `backup_id = str(uuid.uuid4())` (lowercase, hyphenated). Regenerate on collision with an existing id.
  Regex: `^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`. Legacy timestamp ids
  (`^\d{8}T\d{6}Z-[0-9a-f]{6}$`, written by 0.2.0) remain valid when loading. *(Changed 2026-10-31 at the
  user's request; see §18.)* The CLI accepts a unique id prefix of ≥ 4 characters.
- Timestamps are ISO-8601 UTC with second precision and a trailing `Z`: `now.strftime("%Y-%m-%dT%H:%M:%SZ")`.
  Use helpers `iso(dt)` and `parse_iso(s)` in `core/clock.py`. **Never** use naive datetimes.
- `Clock` protocol: `now() -> datetime` (tz-aware UTC). `SystemClock` for production, `FrozenClock(dt)` with
  `.advance(days=…)` for tests. Every time-dependent function takes a clock or an explicit `now`.

### 6.3 `content_hash`
`"sha256:" + sha256("".join(f"{e.path}\0{e.sha256}\n" for e in sorted(files, key=path))).hexdigest()`.
It's used for duplicate detection. It's independent of mtimes, so a re-saved identical file still counts as a
duplicate.

### 6.4 Ledger file shape
```json
{
  "schema_version": 1,
  "app_version": "0.1.0",
  "updated_at": "2026-10-31T19:30:00Z",
  "backups": [ { "...BackupRecord..." } ],
  "events":  [ { "ts": "…", "type": "backup", "backup_id": "…", "details": {} } ]
}
```
A full example record:
```json
{
  "id": "20261031T193000Z-a1b2c3",
  "module_id": "my_summer_car",
  "module_version": "1.0.0",
  "location_id": "default",
  "location_path": "/mnt/peripheralSSD/SteamLibrary/steamapps/compatdata/516750/pfx/drive_c/users/steamuser/AppData/LocalLow/Amistech/My Summer Car",
  "kind": "manual",
  "pre_restore_for": null,
  "label": "Before first drive to Peräjärvi",
  "notes": "",
  "created_at": "2026-10-31T19:30:00Z",
  "source_newest_mtime": "2026-10-31T19:22:04Z",
  "host": "cachyos",
  "app_version": "0.1.0",
  "archive": "backups/my_summer_car/default/20261031T193000Z-a1b2c3.tar.zst",
  "archive_size": 412345,
  "total_size": 1789013,
  "file_count": 6,
  "content_hash": "sha256:…",
  "files": [
    {"path": "defaultES2File.txt", "size": 64194, "sha256": "…", "mtime": "2026-10-31T19:21:58Z", "role": "save", "restore_default": true}
  ],
  "game_meta": {
    "money":       {"label": "Money", "value": 2736.99, "display": "2,736.99 mk"},
    "days_passed": {"label": "Days passed", "value": 1, "display": "1"}
  },
  "meta_errors": [],
  "starred": false,
  "starred_at": null,
  "retention": {"state": "active", "marked_at": null, "delete_after": null}
}
```
Events `details` per type:
| type | details |
|---|---|
| backup | `{"kind","file_count","archive_size","duration_ms"}` |
| restore | `{"files":[…],"pre_restore_backup":id\|null,"target":path}` |
| delete | `{"reason":"user","was_starred":bool}` |
| mark / unmark | `{"delete_after":…}` / `{"reason":"within_keep"\|"starred"}` |
| purge | `{"reason":"retention","marked_at":…}` |
| star / unstar | `{}` |
| edit | `{"fields":["label","notes"]}` |
| integrity | `{"missing_archives":[ids],"orphans":[paths],"cleaned_tmp":n}` |
| adopt | `{"archive":path}` |

The events list is never truncated in v1 (the "fatass" ledger is fine). Each mutation appends exactly one
event per affected backup.

### 6.5 Ledger I/O (`core/ledger.py`)
```python
class Ledger:
    backups: list[BackupRecord]; events: list[Event]; extra: dict
    @classmethod
    def load(cls, path: Path) -> tuple["Ledger", list[str]]   # (ledger, warnings)
    def save(self, path: Path, clock: Clock) -> None
    def get(self, backup_id) -> BackupRecord                  # raises BackupNotFoundError
    def add(self, rec), remove(self, backup_id), append_event(self, ev)
    def group(self, module_id, location_id) -> list[BackupRecord]  # newest first
```
**Load algorithm:**
1. If `ledger.json` is missing → if `ledger.json.bak` exists, load it with the warning "ledger.json missing;
   restored from backup copy". Otherwise return an empty ledger.
2. Parse JSON → `migrate(data)` → validate → build objects.
3. On `JSONDecodeError` or a validation failure: copy the bad file to `ledger.json.corrupt-<YYYYmmddTHHMMSSZ>`,
   then try `.bak` (same steps). If `.bak` is OK → return it plus a warning. If `.bak` is also bad → raise
   `LedgerError` with the hint "Corrupt copies were kept as ledger.json.corrupt-*". **Never** silently start
   empty when a ledger file existed.

**Save algorithm (atomic):**
1. Sort `backups` by `created_at` desc, then `id` desc. Set `updated_at` and `app_version`.
2. `json.dumps(…, indent=2, ensure_ascii=False, sort_keys=True) + "\n"`.
3. `fsutil.atomic_write_bytes(path, data, backup_suffix=".bak")`, which:
   writes `path.tmp` → `flush` + `os.fsync` → if `path` exists, `os.replace(path, path.bak)`, preceded by
   `shutil.copy2(path, path.bak.tmp)` + `os.replace(path.bak.tmp, path.bak)` so `.bak` is itself atomic →
   `os.replace(path.tmp, path)` → `fsync_dir(path.parent)`.

**Validation** (`validate(data) -> list[str]` of problems; any problem means invalid): top-level keys and
types; every record has the required keys with the right types; `id` matches the regex; `kind`/`state` are
valid enum values; `archive` is relative and contains no `..`; ids are unique.

**Migrations:** `MIGRATIONS: dict[int, Callable[[dict], dict]] = {}` and `CURRENT_SCHEMA = 1`. `migrate()`
applies steps until it reaches `CURRENT_SCHEMA`. If `schema_version > CURRENT_SCHEMA` → raise `LedgerError("ledger
was written by a newer Saver")`. Ship it with a test that registers a fake `0 → 1` migration.

### 6.6 Write-ordering invariants (crash safety)
- **Backup:** the archive is final (renamed) **before** the record is added and the ledger saved. A crash
  leaves at most an orphan archive (found by the integrity check).
- **Delete/purge:** remove the record, append the event and save the ledger **before** unlinking the
  archive. A crash leaves at most an orphan archive.
- So the ledger never references a non-existent archive because of our own ordering. Externally deleted
  archives are flagged by the integrity check.

---

## 7. Settings (`core/settings.py`)

Path: `data/settings.json` (§5.3). Written atomically (same helper, no `.bak` needed). Missing → defaults.
Unknown keys are preserved. Invalid values → fall back to the default for that key, log a WARNING, and
surface the warning in the UI banner.
```json
{
  "schema_version": 1,
  "retention":   {"keep": 10, "grace_days": 60},
  "compression": {"level": 10},
  "verify_after_write": true,
  "extra_module_dirs": [],
  "steam_roots": [],
  "module_overrides": { "my_summer_car": { "save_dir": "/abs/path" } }
}
```
| Key | Type / bounds | Meaning |
|---|---|---|
| `retention.keep` | int 1–1000 | Unstarred backups kept per location |
| `retention.grace_days` | int 1–3650 | Days from mark to purge |
| `compression.level` | int 1–22 | zstd level |
| `verify_after_write` | bool | Re-read and hash the archive after writing |
| `extra_module_dirs` | list[str] | Extra dirs scanned after `modules/`. Relative paths resolve against the project root. |
| `steam_roots` | list[str] | Prepended to platform defaults. Env `SAVER_STEAM_ROOTS` (`:`-separated) **replaces** all roots (tests). |
| `module_overrides.<id>.save_dir` | str | Forces the module's save dir (hint shown when not found) |

API: `Settings.load(path) -> (Settings, warnings)`, `settings.save(path)`. Typed attribute access
(`settings.retention.keep`, …).

---

## 8. Archive format (`core/storage.py`)

### 8.1 Layout on disk
```
data/backups/<module_id>/<location_id>/<backup_id>.tar.zst
```
### 8.2 Archive contents
```
manifest.json            # first member: BackupRecord.to_dict() minus "retention", "starred", "starred_at"
files/<relative path>    # one member per FileEntry, POSIX separators, regular files only
```
TarInfo for each file: `mode=0o644`, `uid=gid=0`, `uname=gname=""`, `mtime` = the source mtime (int).
The manifest gets `mtime = created_at`. Use `format=tarfile.PAX_FORMAT` (UTF-8 names).

### 8.3 API
```python
@dataclass
class SnapshotFile: rel: str; staged: Path; size: int; sha256: str; mtime: float; role: str; restore_default: bool

def write_archive(dest: Path, manifest: dict, files: list[SnapshotFile], level: int) -> int   # returns archive size
def verify_archive(path: Path, expected: list[FileEntry]) -> None      # raises IntegrityError
def read_manifest(path: Path) -> dict
def extract_members(path: Path, rels: list[str], out_dir: Path, expected: dict[str, FileEntry]) -> dict[str, Path]
```
**`write_archive`:** `tmp = dest.with_name(dest.name + ".tmp")`. Then
`tarfile.open(tmp, "w:zst", level=level, format=PAX_FORMAT)`, add the manifest from `io.BytesIO`, then add
each staged file with `addfile(info, fileobj)`. Close, fsync the file, `os.replace(tmp, dest)`, fsync the
dir. Return `dest.stat().st_size`. On any exception, unlink `tmp` and re-raise as `StorageError`.

**`verify_archive`:** open `r:zst`, iterate members, and stream-hash every `files/*` member. It must match
the expected set exactly (no missing, no extra, sha and size equal). The manifest must parse.

**`extract_members`** (used by restore): **never** use `extractall`. For each requested rel, the member is
`f"files/{rel}"`. Reject the member if: it's not `isreg()`, its name is absolute, it contains `..` or a
backslash, or the normalized path escapes `files/`. Stream it to `out_dir/rel` (`mkdir` parents) while
hashing, then compare with `expected[rel].sha256` and `size`. On a mismatch, delete the partial output and
raise `IntegrityError`. Return `{rel: path}`.

### 8.4 Compression expectations
At the default level 10, the 1.8 MB MSC save should compress well (the ES2 data is repetitive). A test
asserts archive size < total size on a synthetic dataset. Record the real ratio in §18 during Gate B.

---

## 9. Platform layer and Steam/Proton discovery

### 9.1 `platform/base.py`
```python
class Platform(Protocol):
    name: str                                         # "linux"
    def default_steam_roots(self) -> list[Path]: ...
    def is_process_running(self, names: Iterable[str]) -> bool: ...
    def running_processes(self, names: Iterable[str]) -> list[tuple[int, str]]: ...   # (pid, matched name)
    def open_folder(self, path: Path) -> None: ...
```
`platform/__init__.py`: `get_platform() -> Platform` returns `LinuxPlatform()` if `sys.platform == "linux"`,
else raises `ConfigError("Saver v1 supports Linux only")`.

### 9.2 `platform/linux.py`
- `default_steam_roots()`: candidates `~/.local/share/Steam`, `~/.steam/steam`, `~/.steam/root`,
  `~/.var/app/com.valvesoftware.Steam/.local/share/Steam`. Keep those that exist and contain `steamapps/`.
  Dedupe by `resolve()`, preserving order.
- `running_processes(names)`: lowercase the names. For each `/proc/<digits>/cmdline`: read the bytes (ignore
  `OSError`), split on `\0`, and for each arg take the basename after splitting on both `/` and `\\`, then
  lowercase it. Compare with the names. Also check `/proc/<pid>/comm` (it's truncated to 15 chars, so compare
  against `name[:15]`). This catches Wine/Proton paths like `Z:\mnt\…\mysummercar.exe` and plain
  `mysummercar.exe`.
- `open_folder(path)`: `subprocess.Popen(["xdg-open", str(path)], start_new_session=True)` with stdout/stderr
  to DEVNULL.

### 9.3 `platform/vdf.py`: KeyValues text parser
Grammar (Valve text KeyValues as found in `libraryfolders.vdf` / `appmanifest_*.acf`):
```
document := pair*
pair     := key ( value | "{" pair* "}" )
key/value:= quoted-string | bare-token
quoted   := '"' ( '\\' escape | any-but-quote )* '"'   escapes: \n \t \\ \"
comment  := '//' to end of line
whitespace ignored. Conditional suffixes like [$WIN32] after a value are skipped.
```
`parse_vdf(text: str) -> dict[str, Any]`. Nested blocks become dicts. A duplicate key keeps the **last**
value. Malformed input raises `ValueError` with the line number. Write it as a small tokenizer plus a
recursive descent parser (~80 lines). Test it with the verified real sample shape (§2) reproduced in a
fixture.

### 9.4 `platform/steam.py`
```python
def library_paths(steam_roots: list[Path]) -> list[Path]
    # for each root: parse root/steamapps/libraryfolders.vdf → libraryfolders.*.path; always include root itself.
    # Keep existing dirs with steamapps/, dedupe by resolve(), preserve order.
def find_app_install(app_id: int, libs: list[Path]) -> Path | None     # lib containing steamapps/appmanifest_<id>.acf
def find_compatdata(app_id: int, libs: list[Path]) -> Path | None
    # Search ALL libs for steamapps/compatdata/<id>/pfx. Prefer the install library if several match.
def proton_user_dir(app_id: int, libs: list[Path]) -> Path | None      # compatdata/<id>/pfx/drive_c/users/steamuser
```
A missing or invalid `libraryfolders.vdf` → log a WARNING and fall back to the root itself.

---

## 10. Module API and loader

### 10.1 `src/saver/module_api.py` (the stable public surface, `API_VERSION = 1`)
```python
API_VERSION = 1

@dataclass(frozen=True, slots=True)
class FileSpec:
    pattern: str                  # glob relative to save dir. "*" is non-recursive; "**/" enables recursion
    role: str = "save"            # "save" | "progress" | "settings" | "other"
    required: bool = False        # backup fails if this pattern matches nothing
    restore_default: bool = True  # pre-ticked in the restore dialog
    description: str = ""

@dataclass(frozen=True, slots=True)
class SaveLocation:
    location_id: str              # slug [a-z0-9_-]{1,40}
    path: Path
    display_name: str

@dataclass(frozen=True, slots=True)
class MetaField:
    label: str
    value: str | int | float | bool | None
    display: str | None = None

class HostContext(Protocol):
    log: logging.Logger                                  # child logger "saver.module.<id>"
    def steam_roots(self) -> list[Path]: ...
    def steam_libraries(self) -> list[Path]: ...
    def proton_user_dir(self, app_id: int) -> Path | None: ...
    def override_save_dir(self, module_id: str) -> Path | None: ...

class GameModule(ABC):
    id: ClassVar[str]
    display_name: ClassVar[str]
    version: ClassVar[str]
    api_version: ClassVar[int] = API_VERSION
    steam_app_id: ClassVar[int | None] = None
    process_names: ClassVar[tuple[str, ...]] = ()
    include: ClassVar[tuple[FileSpec, ...]]
    exclude: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    def locate(self, ctx: HostContext) -> list[SaveLocation]:
        """Return candidate save locations (may not exist yet). [] if the game can't be found."""
    def extract_metadata(self, save_dir: Path, ctx: HostContext) -> dict[str, MetaField]:
        """Best effort. Called on the snapshot copy, never the live dir. May raise; the host catches."""
        return {}
    def validate(self, save_dir: Path, ctx: HostContext) -> list[str]:
        """Human-readable warnings about the live save dir (non-fatal)."""
        return []
    def restore_notices(self, save_dir: Path, ctx: HostContext) -> list[str]:
        """Extra warnings shown in the restore dialog."""
        return []
```
`__all__` exports exactly these names. **Changing this file's surface requires bumping `API_VERSION` and a
§18 note.**

### 10.2 Host context implementation
`core/engine.py` defines `_HostContext` (a concrete class) built from settings and the platform.
`override_save_dir` returns `Path(settings.module_overrides[id]["save_dir"]).expanduser()` if it's set.

### 10.3 File resolution (`core/resolve.py`)
```python
@dataclass
class ResolvedFile: rel: str; abs: Path; spec: FileSpec
def resolve_files(module: GameModule, save_dir: Path) -> tuple[list[ResolvedFile], list[str]]  # (files, warnings)
```
Algorithm:
1. If `save_dir` isn't a dir → return `([], ["save folder does not exist"])`.
2. Candidates: if any include pattern contains `**`, use `save_dir.rglob("*")`, else `save_dir.iterdir()`.
   Keep regular files only. **Skip symlinks** (with the warning "skipped symlink X") and skip
   `.saver-staging-*` dirs.
3. For each candidate, `rel = candidate.relative_to(save_dir).as_posix()`. Drop it if `rel` matches any
   `exclude` glob (`fnmatch.fnmatchcase` on the rel path). Otherwise the **first** include spec whose
   pattern matches claims it. A file nobody claims is ignored.
4. Required check: a spec with `required=True` that claimed nothing → collect its pattern into `missing`.
   The caller raises `MissingRequiredFilesError(missing)` during a backup. The location status just reports
   it.
5. Sort the result by `rel`.

### 10.4 Loader (`core/module_loader.py`)
```python
@dataclass
class LoadedModule: module: GameModule; source: Path
@dataclass
class LoadReport: modules: dict[str, LoadedModule]; errors: list[tuple[Path, str]]

def load_modules(dirs: list[Path]) -> LoadReport
```
Algorithm:
1. `dirs = [builtin_modules_dir(), *extra_module_dirs]`. Skip dirs that don't exist (no error for missing
   extra dirs, just a warning).
2. For each dir, for each `sorted(dir.glob("*.py"))` whose name doesn't start with `_` or `.`:
   - `name = f"saver_mod_{hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:8]}_{path.stem}"`.
   - `spec = importlib.util.spec_from_file_location(name, path)`, `mod = module_from_spec(spec)`,
     `sys.modules[name] = mod`, `spec.loader.exec_module(mod)`. Wrap everything in
     `try/except BaseException` (but re-raise `KeyboardInterrupt`). On failure: record
     `(path, "import failed: <type>: <msg>")` and `sys.modules.pop(name)`.
   - Classes = `[c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, GameModule) and c is not GameModule and c.__module__ == name and not inspect.isabstract(c)]`.
     No classes → error "no GameModule subclass found".
   - For each class, validate: `id` matches `^[a-z0-9_-]{1,40}$`; `display_name` and `version` are non-empty
     strings; `api_version == API_VERSION`; `include` is a non-empty tuple of `FileSpec`; `process_names`
     is a tuple of str. Then instantiate with no args. On a duplicate `id` → error "duplicate id X (already
     loaded from Y)". The first one wins.
3. Return the `LoadReport`.
4. **Reload:** `SaverService.reload_modules()` → if `busy`, raise `SaverError("Cannot reload while an
   operation is running")`. Otherwise pop every `saver_mod_*` from `sys.modules`, call `load_modules` again,
   swap the registry atomically, and return the new report.

---

## 11. Core service (`core/engine.py`)

`SaverService` is the only API for the UI and CLI. Construct it with `SaverService.open(clock=SystemClock(), platform=None, lock_role="gui"|"cli")`,
which does the startup sequence (§11.1). It's a context manager; `close()` releases the lock.

### 11.1 Startup sequence (`open`)
1. `setup_logging` (the caller chooses verbosity), then `paths.data_root()` (mkdir).
2. Acquire `InstanceLock` → `LockHeldError` propagates.
3. `Settings.load` → collect warnings.
4. `Ledger.load` → collect warnings (recovered-from-bak etc.). `LedgerError` propagates; the UI shows it
   and exits.
5. `load_modules` → keep the report.
6. `integrity_check(clean=True)` (§11.9) → keep the report.
7. `apply_retention()` (§12) → keep the `RetentionDecision`, especially any purges done at startup.
8. Store `startup_notices: list[Notice]` (level, text, action key) for the UI banner and CLI stderr.

### 11.2 Queries
| Method | Returns |
|---|---|
| `modules() -> list[ModuleInfo]` | id, display_name, version, source path, steam_app_id |
| `load_errors() -> list[tuple[Path,str]]` | |
| `locations(module_id) -> list[LocationStatus]` | For each `SaveLocation`: `exists`, `files: list[ResolvedFile]`, `missing_required`, `total_size`, `newest_mtime`, `warnings` (resolve + `validate()`), `backup_count`, `game_running`. A raising `locate()` returns `[]`, and the error is added to `load_errors`-like `module_runtime_errors`. |
| `backups(module_id=None, location_id=None, *, starred=None, marked=None) -> list[BackupRecord]` | Newest first |
| `get(backup_id) -> BackupRecord` | |
| `is_game_running(module_id) -> bool` | `platform.is_process_running(module.process_names)`. Always False if `process_names` is empty. |
| `retention_status() -> RetentionStatus` | `marked: list[BackupRecord]` (sorted by `delete_after`), `earliest_delete_after`, `keep`, `grace_days` |
| `check_duplicate(module_id, location_id) -> BackupRecord \| None` | Hashes the current live files (resolve + sha256) and returns the newest record in the group with an equal `content_hash` |

### 11.3 `create_backup(module_id, location_id, *, label="", notes="", star=False, kind=MANUAL, pre_restore_for=None, allow_duplicate=True) -> BackupResult`
`BackupResult = (record, warnings: list[str])`.
1. Acquire the RLock and set `busy`. Look up the module (`ModuleNotLoadedError`) and the location
   (`LocationNotFoundError` if no `SaveLocation` with that id, or its path doesn't exist).
2. `files, warns = resolve_files(...)`. A required spec missing → `MissingRequiredFilesError`. Zero files →
   `StorageError("nothing to back up")`.
3. If `not allow_duplicate`: `dup = check_duplicate(...)`, and if found → `DuplicateBackupError(existing_id)`.
4. If the game is running → append the warning "My Summer Car is running; the save may be mid-write" (it
   uses the module's display name). Don't block.
5. **Snapshot** (consistency): `snap = tmp_root()/backup_id`. For attempt 1..3:
   - For each file: record `st1 = stat`, copy to `snap/rel` while hashing (`shutil.copyfileobj` through a
     hashing wrapper, 1 MiB chunks), record `st2 = stat`.
   - If any file has `(st1.st_size, st1.st_mtime_ns) != (st2.…)`, or vanished → wipe `snap`, sleep 0.5 s, and
     retry.
   - After 3 failed attempts → `SaveChangingError("The save kept changing while copying. Is the game saving
     right now?")`.
6. `meta = module.extract_metadata(snap, ctx)` in a try/except. On an exception → `meta = {}` and
   `meta_errors = [repr(e)]`. Validate that the result is a `dict[str, MetaField]`; drop bad entries, adding
   a meta_error for each.
7. Build `FileEntry`s and the `BackupRecord` (sizes, `content_hash`, `source_newest_mtime` = max mtime,
   `host = socket.gethostname()`, `archive` relative path, `starred=star`, `starred_at` if starred).
8. `write_archive(dest, manifest, snapshot_files, settings.compression.level)`. If
   `settings.verify_after_write` → `verify_archive`. On failure → unlink dest and raise.
9. `ledger.add(record)`, `append_event(BACKUP)` (and `STAR` if starred), `ledger.save()`.
10. `finally`: remove `snap` (`shutil.rmtree(ignore_errors=True)`), clear `busy`.
11. `decision = apply_retention()`. If it marked anything new, add the warning "N backup(s) are now beyond
    the newest K and will be deleted on DATE. Star a backup to keep it forever."
12. Return the result.

### 11.4 `restore_plan(backup_id) -> RestorePlan`
```python
@dataclass
class RestorePlanFile: path: str; size: int; role: str; restore_default: bool; exists_in_target: bool; differs: bool | None
@dataclass
class RestorePlan:
    backup: BackupRecord; target: Path | None; target_exists: bool; target_has_files: bool
    files: list[RestorePlanFile]; game_running: bool; can_restore: bool; blockers: list[str]; warnings: list[str]
```
- `target` = the **current** resolved path of `(module_id, location_id)`, not `location_path` from the
  record (the game may have moved libraries). If the module isn't loaded → blocker "Module X is not
  loaded". If the location isn't found → blocker "Save location not found; set a path override in
  Settings → Steam".
- If `target != record.location_path` → warning "The save folder moved since this backup was made: <old> →
  <new>".
- `differs` = the target file exists and its sha256 differs (None if it doesn't exist).
- warnings += `module.restore_notices(target, ctx)`.
- `game_running` → blocker "Close <display_name> before restoring".
- `can_restore = not blockers`.

### 11.5 `restore(backup_id, files: list[str], *, backup_current: bool) -> RestoreResult`
`RestoreResult = (restored: list[str], pre_restore_id: str | None, warnings)`.
1. RLock and `busy`. Recompute the plan. If `not can_restore` → raise `GameRunningError` /
   `LocationNotFoundError` / `ModuleNotLoadedError` as appropriate. An empty `files`, or names not in the
   record → `SaverError`.
2. `verify_archive(archive, record.files)` (the full archive, cheap) → `IntegrityError` aborts.
3. If `backup_current and plan.target_has_files` → `pre = create_backup(module, location,
   kind=PRE_RESTORE, pre_restore_for=backup_id, label=f"Auto: before restoring {short_label}",
   allow_duplicate=True)`. (Call the internal `_create_backup_locked` to avoid re-entrancy issues.) **Any
   failure → raise `RestoreError("Could not back up the current save, so nothing was restored")`.**
4. `target.mkdir(parents=True, exist_ok=True)`. Make `staging = target/f".saver-staging-{token_hex(4)}"`.
   `extract_members(archive, files, staging, expected)`.
5. For each file (sorted): `dst = target/rel`, `dst.parent.mkdir`, `os.replace(staging/rel, dst)`,
   `os.utime(dst, (mtime, mtime))` from the `FileEntry`, and `chmod 0o644`. Track `replaced`. On an
   exception mid-way → raise `RestoreError(f"Restore stopped after {n} files", replaced=…, pre_restore_id=…)`
   with the hint "Your previous save is in backup <id>".
6. `finally`: `shutil.rmtree(staging, ignore_errors=True)`.
7. `append_event(RESTORE, details)`, `ledger.save()`, clear `busy`.
8. Files in the target that weren't selected, or aren't in the backup, are **left untouched**.

### 11.6 `delete_backup(backup_id, *, force_starred=False)`
1. RLock. Get the record. If starred and not `force_starred` → `StarredBackupError`.
2. `ledger.remove`, `append_event(DELETE, {"reason":"user","was_starred":…})`, `ledger.save()`.
3. Unlink the archive (a missing archive is fine). Remove empty parent dirs up to `backups/`.
4. `apply_retention()` (this may unmark older backups).

### 11.7 `update_backup(backup_id, *, label=None, notes=None)`
Trim the label to ≤ 120 chars and notes to ≤ 10,000. Append an `EDIT` event listing the changed fields.
Save.

### 11.8 `set_starred(backup_id, starred: bool)`
No-op if it's unchanged. Otherwise set `starred`/`starred_at`, append `STAR`/`UNSTAR`, save, then run
`apply_retention()`.

### 11.9 `integrity_check(*, clean: bool) -> IntegrityReport`
- `missing_archives`: records whose `data_root/archive` doesn't exist. They're **not** auto-removed; the UI
  shows them with a "missing" badge and allows delete only.
- `orphans`: `*.tar.zst` under `backups/` not referenced by any record.
- `clean=True`: delete `*.tar.zst.tmp` under `backups/`, everything under `tmp/`, and any
  `.saver-staging-*` dirs in known module locations. Count them.
- Append one `INTEGRITY` event only when something was found or cleaned.

### 11.10 `adopt_orphans() -> list[str]` (P13)
For each orphan: `read_manifest` → validate → if the id isn't in the ledger, re-add it with `retention`
active and `starred` false → append `ADOPT` → save → run retention. Invalid manifests are reported, never
deleted.

---

## 12. Retention and starring

### 12.1 Pure function (`core/retention.py`)
```python
@dataclass
class RetentionDecision:
    mark: list[tuple[str, str]]     # (backup_id, delete_after iso)
    unmark: list[tuple[str, str]]   # (backup_id, reason: "within_keep" | "starred")
    purge: list[str]

def decide(records: list[BackupRecord], now: datetime, keep: int, grace_days: int) -> RetentionDecision
```
Algorithm, per `(module_id, location_id)` group:
```
starred = [r for r in group if r.starred]
for r in starred: if r.retention.state == MARKED: unmark(r, "starred")
pool = sorted([r for r in group if not r.starred], key=(created_at, id), reverse=True)
for idx, r in enumerate(pool):
    if idx < keep:
        if r.state == MARKED: unmark(r, "within_keep")
    else:
        if r.state == ACTIVE: mark(r, delete_after = now + grace_days)
        elif parse(r.delete_after) <= now: purge(r)
```
Notes:
- Both `manual` and `pre_restore` backups count toward `keep`.
- A record that becomes marked in this run is never purged in the same run.
- Changing `grace_days` in Settings does **not** retroactively change existing `delete_after` dates.
  Document this in the Settings tooltip.
- Unstarring an old backup → it's marked with a fresh `now + grace_days`.

### 12.2 Applying it (`SaverService.apply_retention() -> RetentionDecision`)
Under the RLock: `decide(...)` → apply marks/unmarks to the records → for each purge: **re-check `not
r.starred`** (defensive), then delete as in §11.6 steps 2–3 with event `PURGE`. Mark/unmark events are
appended. Save once. Called at startup, after every backup/delete/star/unstar, and after a settings change
to `keep`.

### 12.3 User-facing behavior
- Banner while `retention_status().marked` is non-empty: *"N backup(s) are beyond the newest K and will be
  deleted automatically, starting <earliest date>. Star a backup to keep it forever."* Buttons: **Show**
  (sets the table filter to "Marked") and **Delete now** (confirm → deletes all marked).
- After a backup that newly marks something, show an info dialog once with the same text (GUI) or a stderr
  warning (CLI).
- Purges that happen at startup → a banner: "Deleted N expired backup(s)", with a **Details** button that
  shows the ids and labels.

---

## 13. My Summer Car module (`modules/my_summer_car.py`)

### 13.1 Identity
```python
class MySummerCar(GameModule):
    id = "my_summer_car"
    display_name = "My Summer Car"
    version = "1.0.0"
    steam_app_id = 516750
    process_names = ("mysummercar.exe",)
    SAVE_SUBDIR = Path("AppData/LocalLow/Amistech/My Summer Car")
```

### 13.2 `locate`
```python
def locate(self, ctx):
    override = ctx.override_save_dir(self.id)
    if override: return [SaveLocation("default", override, "Custom path (override)")]
    user = ctx.proton_user_dir(self.steam_app_id)
    if user is None: return []
    lib = user.parents[4]   # …/steamapps/compatdata/516750/pfx/drive_c/users/steamuser → library root
    return [SaveLocation("default", user / self.SAVE_SUBDIR, f"Proton prefix ({lib})")]
```
(Compute the library label robustly. Don't trust a fixed parent index without testing it against the
fixture layout.)

### 13.3 Files: what is needed to restore
| Pattern | role | required | restore_default | Rationale |
|---|---|---|---|---|
| `defaultES2File.txt` | save | ✔ | ✔ | Main world/player/vehicle state |
| `items.txt` | save | ✔ | ✔ | Item state; must match the main save |
| `meshsave.txt` | save | ✔ | ✔ | Car part mesh/damage; must match the main save |
| `graveyard.txt` | progress |  | ✔ | Dead-character record. Ticked for point-in-time consistency (gameplay effect unverified) |
| `trophies.txt` | progress |  | ☐ | Cumulative trophy unlocks. Restoring an old one could revoke unlocks |
| `options.txt` | settings |  | ☐ | Graphics and controls, not game state |
| `*` | other |  | ☐ | Catch-all for files added by future game versions |

`exclude = ("steam_autocloud.vdf", ".saver-staging-*")`.
Order matters: specific patterns come first and `*` last (the first match wins, §10.3).

### 13.4 ES2 binary format *(verified by parsing every real save file end-to-end)*
All six data files parse **sequentially with zero desync**, and every payload ends with `0x7B` (`{`):
`defaultES2File.txt` 1368 entries, `items.txt` 233, `graveyard.txt` 4, `trophies.txt` 6, `options.txt` 49,
`meshsave.txt` 12.
```
file    := entry*
entry   := 0x7E  u8:key_len  key[key_len] (UTF-8)  i32le:payload_len  payload[payload_len]
payload := scalar | list | dict            (always ends with 0x7B)
scalar  := 0xFF  type_hash[4]  value…  0x7B
list    := 0x53  0xFF  elem_hash[4]  0x00  i32le:count  elem*  0x7B      ('S')
dict    := 0x52  0xFF  key_hash[4]  val_hash[4]  0x00 0x00  i32le:count  (key val)*  0x7B   ('R')
string  := 7-bit-encoded length (.NET BinaryWriter style)  UTF-8 bytes
```
Type hashes (byte order as it appears in the file):
| hash | type | value bytes |
|---|---|---|
| `9c 7c 4d ad` | bool | 1 |
| `56 08 a8 e2` | int32 LE | 4 |
| `6b d7 3e 6e` | float32 LE | 4 |
| `ee f1 e9 fd` | string | 7-bit len + bytes |
| `46 dc 66 ec` | Vector3 | 12 (3×f32) |
| `31 4b cf 32` | Color | 16 (4×f32) |
| `76 fa 7a 09` | Transform | variable. Skip. |
| `df e8 48 90` | Mesh | variable. Skip. |

Real examples (hex): `PlayerMoney` payload `ff 6b d7 3e 6e <f32> 7b` → 2736.99. `PlayerPermaDeath`
`ff 9c 7c 4d ad 00 7b` → False. `graveyard.txt` `Deathdates` payload
`53 ff ee f1 e9 fd 00 01 00 00 00 14 "string(+ 31.10.1995)" 7b` (count = 1). Note that list string elements
literally contain text like `string(...)` / `int(0)`.

**`src/saver/es2.py`** (shared, tolerant reader):
```python
@dataclass
class ES2Entry: key: str; payload: bytes
def iter_entries(data: bytes) -> Iterator[ES2Entry]       # sequential; stops cleanly at the first desync (logs debug)
def read_scalars(data: bytes) -> dict[str, bool | int | float | str]   # only bool/int/float/string scalars
def read_list_count(payload: bytes) -> int | None          # for 0x53 lists
```
Rules: bounds-check every read. A negative or too-large `payload_len` → stop. Never raise on malformed
input; return what was parsed. Unknown types are skipped (the payload length makes skipping trivial).

### 13.5 Metadata (`extract_metadata(save_dir)`)
| key | source | label | display |
|---|---|---|---|
| `money` | `defaultES2File.txt` → `PlayerMoney` (float) | Money | `f"{v:,.2f} mk"` |
| `days_passed` | `StatsDaysPassed` (int) | Days passed | `str(v)` |
| `world_day` | `WorldDay` (int, verified = 2) | World day (raw) | `str(v)` (semantics unverified) |
| `world_time` | `WorldTime` (int, verified = 8) | World time (raw) | `str(v)` (semantics unverified) |
| `permadeath` | `PlayerPermaDeath` (bool) | Permadeath mode | `"Yes"`/`"No"` |
| `graveyard_entries` | `graveyard.txt` → `read_list_count(Deathdates)` | Graveyard entries | `str(n)` |

Missing keys or files are simply omitted. Don't add more fields in v1.

### 13.6 `validate` / `restore_notices`
- `validate`: if `defaultES2File.txt` is missing → "No main save file found (new game, or the character
  died?)". If `steam_autocloud.vdf` is present → "Steam Cloud is enabled for this game".
- `restore_notices`: if `steam_autocloud.vdf` is present → "Steam Cloud is on. Steam may sync or flag a
  conflict on next launch. If the old save reappears, disable Steam Cloud for My Summer Car (Steam →
  Properties → General) and restore again." Always add: "Make sure My Summer Car is fully closed (not just
  in the menu)."

---

## 14. CLI (`src/saver/cli.py`, argparse, no Qt)

```
./saver --version
./saver [-v] modules            [--json]
./saver [-v] locations [MODULE] [--json]
./saver [-v] list [MODULE] [--location ID] [--starred] [--marked] [--json]
./saver [-v] show BACKUP_ID     [--json]
./saver [-v] backup MODULE [--location ID] [--label TEXT] [--notes TEXT] [--star] [--allow-duplicate]
./saver [-v] restore BACKUP_ID [--files a,b,...] [--all-files] [--no-backup-current] --yes
./saver [-v] star BACKUP_ID | unstar BACKUP_ID
./saver [-v] edit BACKUP_ID [--label TEXT] [--notes TEXT]
./saver [-v] delete BACKUP_ID --yes [--force-starred]
./saver [-v] retention          [--json]
./saver [-v] check              [--adopt-orphans]
```
- **Defaults:** `--location` is `default`. `restore` without `--files` uses the files with
  `restore_default=True`, while `--all-files` selects every file. `restore` and `delete` **require `--yes`**,
  and without it exit 1 with "refusing without --yes". `backup` refuses duplicates unless
  `--allow-duplicate` (exit 1, naming the existing id).
- **Output:** human-readable aligned tables by default (no colors when not a TTY). `--json` prints
  `json.dumps(…, indent=2)` of the same dataclasses' dicts. `list` columns: `★ ID  CREATED(local)  KIND
  SIZE  MONEY  DAYS  LABEL  RETENTION`.
- **Exit codes:** 0 ok · 1 user error (bad args, not found, refused, duplicate, starred) · 2 operation failed
  (storage, integrity, restore error, game running) · 3 lock held.
- Startup notices print to stderr as `notice: …`.
- `main(argv) -> int` never calls `sys.exit` itself (that keeps it testable).

---

## 15. GUI (PySide6)

### 15.1 Bootstrap (`ui/app.py` `run_gui() -> int`)
1. `QApplication(sys.argv)`. Set `applicationName("Saver")`, `organizationName("Saver")`,
   `setDesktopFileName("saver")` (Wayland icon matching), and window icon `QIcon.fromTheme("document-save")`.
2. `SaverService.open(lock_role="gui")` inside try:
   - `LockHeldError` → `QMessageBox.warning("Saver is already running")` → return 3.
   - `LedgerError` → `QMessageBox.critical(message + hint)` → return 2.
3. `MainWindow(service).show()` → `app.exec()` → `service.close()`.
4. Do no blocking work before `show()` beyond `open()`. It's fast for small ledgers; log a warning if it
   takes more than 1 s.

### 15.2 Main window layout
```
┌ Toolbar: [Back up now] [Restore…] [★ Star] [Delete…] | [Refresh] [Settings] ────────────────┐
│ Banner area (0..n stacked Banner widgets: retention / startup purges / module errors / ledger) │
├──────────────┬───────────────────────────────────────────────────────────────────────────────┤
│ Games        │ Location header: My Summer Car · Proton prefix (/mnt/…/SteamLibrary)           │
│ ● My Summer  │   /…/My Summer Car  [Open folder]   6 files · 1.8 MB · last saved by game 19:22 │
│   Car   (7)  │   ⚠ Steam Cloud is enabled for this game                                       │
│ ○ OtherGame  │ Filter: (All) (★ Starred) (Marked)                         [search label…]     │
│   (not found)│ ┌★┬Created────────┬Label──────────┬Kind──────┬Size──────┬Money────┬Days┬Ret.──┐ │
│              │ │★│31 Oct 19:30   │Before drive   │Manual    │403K/1.7M │2,736 mk │ 1  │Kept  │ │
│              │ │☆│30 Oct 22:10   │               │Pre-restore│…        │         │    │Deletes 30 Dec│
│              │ └─┴───────────────┴───────────────┴──────────┴──────────┴─────────┴────┴──────┘ │
│              │ Details: id, created, game saved, host, sizes, files (path/size/role), game     │
│              │ metadata, Label [_____]  Notes [__________]  (save on edit-finished)           │
├──────────────┴───────────────────────────────────────────────────────────────────────────────┤
│ Status bar: last operation result · busy spinner                                             │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```
- The left/right split is a `QSplitter`. The right side is a vertical `QSplitter` (table / details). Sizes,
  window geometry and the selected game persist via `QSettings(ui_state_path(), QSettings.IniFormat)`.
- **Game list** (`game_list.py`): `QListView` + `GameListModel(QAbstractListModel)`. One row per (module,
  location), or one "not found" row when `locate()` returns `[]`. The status icon is green (found),
  grey (not found) or red (module runtime error). It shows the backup count. A "not found" row's tooltip
  says how to set an override, and double-clicking it opens Settings → Steam.
- **Backup table** (`backup_table.py`): `BackupTableModel(QAbstractTableModel)` over
  `list[BackupRecord]` + `BackupFilterProxy(QSortFilterProxyModel)` (filters All/Starred/Marked, plus a label
  substring). Column 0 is ★, drawn as "★"/"☆", and clicking it toggles the star (via the `clicked` signal on
  column 0, run in a worker). The Retention column shows "Kept forever" (starred), "Deletes 30 Dec 2026"
  (marked, in red) or blank. Records with a missing archive are greyed out with a "missing" tooltip. Sorting
  by Created is the default (desc).
- **Context menu** on a row: Restore…, Star/Unstar, Edit label…, Open backups folder, Delete….
- **Keyboard:** Ctrl+B back up, Ctrl+R restore, Del delete, Ctrl+, settings, F5 refresh.
- **Formatting** (`formatting.py`, pure + unit-tested): `human_size(int)` (KiB/MiB, 1 decimal),
  `local_time(iso)` → `"31 Oct 2026 19:30"`, `relative(iso, now)` → `"2 days ago"` for tooltips.

### 15.3 BackupDialog
Fields: Label (`QLineEdit`, max 120), Notes (`QPlainTextEdit`), **"★ Keep forever"** checkbox (unchecked),
a read-only file list preview (path, size, role) from `locations()`. A warning row appears if the game is
running. On accept:
1. Worker: `check_duplicate`. If there's a match → `QMessageBox.question("This save is identical to the backup
   from <date> (<label>). Create another copy anyway?")`. No → abort.
2. Worker: `create_backup(..., allow_duplicate=True)`. On success → status bar "Backed up (403 KB)". Refresh
   and select the new row. Show the retention info dialog if there were new marks (§12.3).

### 15.4 RestoreDialog
Built from `restore_plan(id)`:
- Header: backup label/date, kind, game metadata summary. Target path (with a "moved" warning if relevant).
- File checklist (`QTreeWidget` with checkboxes): path · size · role · "differs"/"same"/"new" badge.
  Pre-ticked from `restore_default`. A "Select all / defaults / none" link row.
- **Checkbox "Backup current save, which will be overwritten?"**, checked by default. It's disabled and
  unchecked, with the tooltip "Nothing to back up, the save folder is empty", when `not target_has_files`.
- Warnings list (yellow) and blockers list (red).
- **Restore** button: disabled when there are blockers or no file is ticked. A `QTimer` (2000 ms)
  re-checks `is_game_running` and updates the blocker live.
- Unticking the checkbox shows an inline caution: "Your current save will be overwritten without a backup."
- On accept → worker `restore(...)`. Success → `QMessageBox.information("Restored N files. Your previous
  save was kept as backup <date>.")`. A `RestoreError` → critical message with the list of replaced files
  and the pre-restore id.

### 15.5 DeleteDialog
Text: "Delete backup from <date> (<label>)? This cannot be undone." If it's the newest backup of its
location → extra line "This is your most recent backup." If it's starred → an extra required checkbox, "I
understand this backup is starred (kept forever)", and the Delete button stays disabled until it's ticked;
then call with `force_starred=True`. Multi-select delete is allowed (it lists the count and the starred
count).

### 15.6 SettingsDialog (tabs)
- **General:** data folder (read-only path + Open folder), compression level (`QSpinBox` 1–22), verify after
  write (checkbox), log folder link.
- **Retention:** keep (`QSpinBox` 1–1000), grace days (`QSpinBox` 1–3650), with the tooltip "Changes apply to
  newly marked backups." A preview label: "With these settings, N backup(s) would be marked." It's computed
  via `retention.decide` on a copy, with no side effects.
- **Modules:** table (id, name, version, source file); errors list (file, message); extra module dirs
  editor (add/remove, `QFileDialog.getExistingDirectory`); **Reload modules** button → worker
  `reload_modules()` → refresh the tab and the main game list. "Open modules folder" button.
- **Steam:** detected Steam roots and libraries (read-only); extra roots editor; per-module save-dir override
  (module dropdown + path picker + Clear).
- OK/Apply → `service.update_settings(new)`, which saves, then runs `apply_retention()` if keep changed,
  then the UI refreshes.

### 15.7 Banners (`banner.py`)
A `Banner(QFrame)` has a level (info/warn/error, colored via the palette's `QPalette` roles plus a subtle
tint), a message, 0..2 action buttons, and a close ✕ (dismiss for this session). Sources: startup notices,
retention status (re-evaluated after each operation), module load errors ("2 modules failed to load ·
Details").

### 15.8 Workers (`workers.py`)
```python
class WorkerSignals(QObject):
    finished = Signal(object)      # result
    failed = Signal(object)        # exception
class Worker(QRunnable):
    def __init__(self, fn, *args, **kwargs): ...
    def run(self): try: result = fn(...) → finished.emit(result) except BaseException as e: failed.emit(e)
def run_in_background(parent, fn, *args, on_done, on_error=None, busy_text="Working…"): ...
```
`MainWindow` keeps a `busy` state: it disables mutating actions, shows `busy_text` plus an indeterminate
`QProgressBar` in the status bar, and re-enables everything on finish. A default `on_error` shows
`SaverError` messages (plus the hint) in a `QMessageBox`, and logs anything unexpected.

### 15.9 Look and feel
Use the native style (Breeze on KDE). Don't use custom stylesheets beyond the banner tint. Use theme icons
via `QIcon.fromTheme(name, fallback QStyle standard icon)`: `document-save` (backup),
`document-revert` (restore), `edit-delete`, `starred-symbolic`/`non-starred-symbolic`, `view-refresh`,
`configure`, `folder-open`. Minimum window size is 900×560. It must look right at 1.0× and fractional
scaling (Gate C checks this on the user's 3440×1440 display).

---

## 16. Test strategy

### 16.1 Layout
`tests/test_<module>.py` per core file, plus `tests/test_cli.py`, `tests/test_layering.py`,
`tests/gui/test_*.py` (marked `gui`), and `tests/test_installer.py` (marked `slow`).

### 16.2 Isolation guard (`tests/conftest.py`, autouse, session- and function-scoped parts)
```python
REPO = Path(__file__).resolve().parents[1]
FORBIDDEN = [Path.home(), Path("/mnt/peripheralSSD/SteamLibrary"), REPO / "data"]

@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    home = tmp_path / "home"; home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"): monkeypatch.setenv(k, str(home / k.lower()))
    monkeypatch.setenv("SAVER_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SAVER_CONFIG_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SAVER_STEAM_ROOTS", str(tmp_path / "steam"))
    monkeypatch.setenv("SAVER_TEST_FORBIDDEN", ":".join(map(str, FORBIDDEN)))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
```
In production code, `fsutil.guard_write(path)` is called by every write/unlink/replace helper in `fsutil`,
`storage`, and the restore path. If env `SAVER_TEST_FORBIDDEN` is set and `path.resolve()` is inside any
listed root (but not inside `tmp_path`, since pytest's tmp is under `/tmp`), it raises `RuntimeError`.
Without the env var it's a no-op. Note: `Path.home()` is captured at import time **before**
monkeypatching, so the real home is forbidden.

`FakePlatform` fixture: `running: set[str]` controls `is_process_running`, `default_steam_roots()` returns
`[]`, and `open_folder` records calls.

### 16.3 Builders (`tests/builders/`)
- `fake_steam.py`: `make_steam_root(tmp, libraries: list[str], apps: dict[int, int])` writes
  `steamapps/libraryfolders.vdf` (in the verified real shape: `"libraryfolders"{ "0"{ "path" … "apps"{…}}}`),
  `appmanifest_<id>.acf` in the chosen library, and `compatdata/<id>/pfx/drive_c/users/steamuser/`. Returns
  the paths. A variant puts the compatdata in a *different* library from the install.
- `es2_builder.py`: `ES2Writer().bool(k,v).int(k,v).float(k,v).string(k,v).string_list(k,[…]).blob(k, hash, n)`
  `.to_bytes()`, producing exactly the §13.4 layout. Self-test: `iter_entries(builder.to_bytes())` round-trips.
- `make_msc_save(dir, money=2736.99, days=1, world_day=2, world_time=8, permadeath=False, deaths=1, extra_files=())`
  writes all 7 files (synthetic), including `steam_autocloud.vdf`.
- `fake_modules/`: `good.py`, `syntax_error.py`, `wrong_api.py`, `dup_id_a.py`/`dup_id_b.py`, `bad_slug.py`,
  `no_class.py`, `raises_in_locate.py`, `raises_in_metadata.py`.
- **No real save bytes are committed.** The only real-derived data is the tiny hex vectors in §13.4, written
  as builder calls.

### 16.4 Required test cases (minimum; agents add more as needed)
| Area | Cases |
|---|---|
| fsutil | atomic write replaces content; crash between tmp write and replace (monkeypatch `os.replace` to raise) leaves the old file intact; `.bak` rotation; guard blocks forbidden paths |
| paths | `SAVER_HOME`; walk-up discovery; failure message; `SAVER_DATA_DIR` override |
| settings | defaults when missing; invalid value → default + warning; unknown keys preserved; atomic save |
| models/ledger | round-trip equality; unknown keys preserved (top level and record); sort order; corrupt → `.bak` + `.corrupt-*` kept; both bad → `LedgerError`; missing main + `.bak` present; newer schema → error; migration hook; validation catches bad id, `..` in archive, duplicate ids |
| storage | write/read/verify; manifest first and equal to the record; sha mismatch → `IntegrityError`; extra/missing member detected; traversal (`files/../x`), absolute, symlink and hardlink members rejected; `.tmp` never left on failure; compression smaller than source |
| vdf/steam | nested/quoted/escaped/comments/conditionals; real-shape `libraryfolders.vdf`; dedupe of aliased roots; compatdata in a non-install library; missing vdf fallback |
| platform | `/proc` scan via a fake proc dir (make `proc_root` a constructor arg for testability); Wine-style backslash path matched; `comm` truncation |
| resolve | first-match-wins; exclude beats include; required missing reported; symlink skipped; `**` recursion only when requested |
| loader | every fake module case; reload picks up an edited file (rewrite the file, reload, version changes); removed file disappears; records of unloaded modules remain listable |
| es2 | builder round-trip; scalars of every type; list count; truncated, garbage and zero-length input never raise |
| MSC module | locate via fake Steam (both layouts) and via override; resolved file set equals the 6 expected + extra unknown → role `other`, `steam_autocloud.vdf` excluded; metadata values; missing graveyard → field omitted; malformed ES2 → partial or empty metadata, no exception; notices |
| engine backup | happy path (record fields, event, archive exists); required missing; zero files; duplicate refused/allowed; game running → warning only; `SaveChangingError` (monkeypatch stat to change); metadata exception → `meta_errors`; snapshot dir cleaned up on failure |
| engine restore | default selection; partial selection leaves other files untouched; pre-restore created and linked; pre-restore failure aborts with **no** target changes; game running → `GameRunningError`; integrity failure aborts; mtime preserved; target dir missing → created and checkbox irrelevant; moved location warning; failure mid-replace → `RestoreError.replaced` |
| engine misc | delete order (monkeypatch unlink to fail → record already gone, orphan reported next start); starred delete refused without force; edit; integrity (missing, orphan, tmp cleanup); lock held → `LockHeldError` |
| retention | 9/10/11/25 backups; unmark after delete; purge exactly at `delete_after` (FrozenClock); newly marked not purged the same run; mixed kinds; groups independent; **starred**: 12 unstarred + 5 starred → 2 marked, 0 starred marked; starring a marked one unmarks it; unstarring an old one gives a fresh grace period; purge guard skips a starred record even if marked in the ledger |
| CLI | every command via `main([...])` with capsys; `--json` parses; exit codes 0/1/2/3; `restore`/`delete` without `--yes` → 1 |
| layering | AST import rules (§5.2) |
| venv guard | `main([])` with monkeypatched `sys.prefix == sys.base_prefix` → returns 1 with the message |
| GUI (`gui`) | MainWindow opens with a seeded service; table shows the rows; the star click toggles; RestoreDialog defaults (checkbox checked, `options.txt`/`trophies.txt` unticked, Restore disabled while FakePlatform reports running, enabled after the next timer tick); DeleteDialog starred checkbox gating; Settings retention preview |
| installer (`slow`) | copy the repo (excluding `.venv`, `data`) to tmp → `installer.sh --no-dev` → `./saver --version` from another cwd succeeds → remove `.venv` → `./saver` exits 1 with the install hint → create `data/marker` → `installer.sh --recreate` → marker still exists |

### 16.5 Conventions
No `time.sleep` in tests: use `FrozenClock` and monkeypatch the retry sleep. Use `qtbot.waitUntil` for GUI
async. Tests must pass in any order (`-p no:randomly` isn't needed, but avoid shared state).

---

## 17. Phases, tasks, acceptance, 🧑 user test gates

### 17.0 Dependency map
```
P00 ─► 🧑A ─► P01 ─┬─► P02 ─► P03 ─────────────┐
                   ├─► P04 ─┐                  │
                   └─► P05 ─┴─► P06 ───────────┼─► P07 ─► P08 ─► P09 ─► P10 ─► 🧑B
                                               │
P10 ─► 🧑B ─► P11 ─► 🧑C ─► P12 ─► 🧑D ─► P12b ─► 🧑D2 ─► P13 ─► 🧑E (release)
```
P02, P04 and P05 may run in parallel after P01 (separate branches, no shared files except
`models.py`/`errors.py`, which P01 owns). Everything else is sequential.

---

### P00: Scaffold, installer, launcher  · branch `phase-00-scaffold` · ends at 🧑 **Gate A**
**Goal:** a fresh clone installs with one command and runs via `./saver` without activation.
Tasks:
- [x] **T00.1** `git init` has been done by the user. Verify `.gitignore` exists and covers §0.1.3. Add
  `docs/testing/.gitkeep`.
- [x] **T00.2** `pyproject.toml` exactly per §3. `src/saver/__init__.py` (`__version__ = "0.1.0"`).
- [x] **T00.3** `src/saver/__main__.py` per §4.3. Stub `cli.py` with `main(argv)` handling only `--version`
  (prints `saver 0.1.0`) and `--help`. Stub `ui/app.py` `run_gui()` that opens an empty `QMainWindow` titled
  "Saver".
- [x] **T00.4** `./saver` per §4.2 (exact). `chmod +x` + `git update-index --chmod=+x`.
- [x] **T00.5** `installer.sh` per §4.1 (all flags). `chmod +x`.
- [x] **T00.6** `modules/` dir with `README.md` (a one-paragraph "drop module files here").
- [x] **T00.7** `tests/conftest.py` with the §16.2 isolation fixture (env parts; `guard_write` comes in P01),
  `tests/test_smoke.py` (imports `saver`, checks the version format), `tests/test_venv_guard.py`,
  `tests/test_installer.py` (`slow`).
- [x] **T00.8** `README.md` stub: Install (`./installer.sh`), Run (`./saver`), the "venv only" note, and the
  "never `git clean -x`" warning.

**Verify (agent):**
```
./installer.sh --check
cd /tmp && /mnt/peripheralSSD/ai_core/project_saver/saver --version     # from bash
fish -c '/mnt/peripheralSSD/ai_core/project_saver/saver --version'     # from fish
.venv/bin/pytest -m slow
/usr/bin/python3 -m saver --version ; echo "exit=$?"   # expect: import error or the venv-guard message, non-zero
```
**Acceptance:** all of the above behave as described; `git status` is clean after the installer runs (no
untracked junk).

**🧑 Gate A: "Does it install and launch on my machine?"** (`docs/testing/GATE-A.md`)
| # | Action | Expected |
|---|---|---|
| A1 | In fish: `cd project_saver; ./installer.sh` | Finishes with "Installed. Run: …/saver" |
| A2 | `./saver --version` | `saver 0.1.0` |
| A3 | `./saver` | An empty "Saver" window opens and looks sharp (not blurry) on the main monitor |
| A4 | `cd ~; /mnt/peripheralSSD/ai_core/project_saver/saver --version` | Works from another dir |
| A5 | `./installer.sh --recreate` | Rebuilds the venv; `data/` is untouched |
| A6 | (optional) `./installer.sh --desktop` | "Saver" appears in the KDE app launcher and opens the window |

---

### P01: Foundations · branch `phase-01-foundations`
**Goal:** errors, clock, fsutil, paths, logging, settings, models, and the instance lock. No business logic yet.
- [x] **T01.1** `core/errors.py` (§5.6, full hierarchy).
- [x] **T01.2** `core/clock.py`: `Clock`, `SystemClock`, `FrozenClock`, `iso()`, `parse_iso()`.
- [x] **T01.3** `core/fsutil.py`: `guard_write`, `atomic_write_bytes(path, data, *, backup_suffix=None)`,
  `atomic_write_json`, `fsync_dir`, `sha256_file(path) -> (hex, size)`, `copy_with_hash(src, dst) -> (hex, size)`,
  `rmtree_quiet`.
- [x] **T01.4** `core/paths.py` (§5.3).
- [x] **T01.5** `core/logging_setup.py` (§5.5).
- [x] **T01.6** `core/settings.py` (§7).
- [x] **T01.7** `core/models.py` (§6.1–6.3), including `content_hash()` and `new_backup_id(clock, existing)`.
- [x] **T01.8** `core/lock.py` (§5.4).
- [x] **T01.9** Tests: fsutil, paths, settings, models (serialization only), lock (a second `InstanceLock` in
  the same process on a different fd → `LockHeldError`), and the `guard_write` hook in conftest.
**Verify:** `.venv/bin/pytest -q` · `.venv/bin/ruff check .`
**Acceptance:** 100 % of §16.4 rows for fsutil, paths and settings pass. `guard_write` demonstrably blocks a
write to `REPO/data` in a test.

---

### P02: Ledger · branch `phase-02-ledger` · needs P01
- [x] **T02.1** `core/ledger.py`: `Ledger` class, `load` (§6.5 algorithm incl. recovery), `save` (atomic +
  `.bak`), `validate`, `migrate`, group/get/add/remove/append_event.
- [x] **T02.2** Golden test: build a record matching §6.4 → `save` → the file content equals the
  committed `tests/golden/ledger_v1.json` (stable ordering).
- [x] **T02.3** All ledger rows of §16.4.
**Acceptance:** a hand-corrupted ledger in a test recovers from `.bak`, the corrupt copy is kept, and the
warning text is returned.

---

### P03: Storage · branch `phase-03-storage` · needs P02
- [x] **T03.1** `core/storage.py`: `write_archive`, `verify_archive`, `read_manifest`, `extract_members`
  (§8).
- [x] **T03.2** Test helpers that craft malicious tars (traversal, absolute, symlink, hardlink) **with mode
  `w:zst`**.
- [x] **T03.3** All storage rows of §16.4.
**Acceptance:** extracting a malicious archive never writes outside `out_dir` (asserted by scanning the
`tmp_path` tree).

---

### P04: Platform and Steam discovery · branch `phase-04-platform` · needs P01
- [x] **T04.1** `platform/base.py`, `platform/__init__.py`.
- [x] **T04.2** `platform/linux.py` (§9.2) with an injectable `proc_root: Path = Path("/proc")` and an
  injectable `home`.
- [x] **T04.3** `platform/vdf.py` (§9.3).
- [x] **T04.4** `platform/steam.py` (§9.4).
- [x] **T04.5** `tests/builders/fake_steam.py` + tests (§16.4 rows vdf/steam/platform).
- [x] **T04.6** Read-only real check (no writes), with output pasted into the commit body:
  `.venv/bin/python -c "from saver.platform import get_platform; from saver.platform.steam import *; p=get_platform(); libs=library_paths(p.default_steam_roots()); print(libs); print(proton_user_dir(516750, libs))"`
  Expected: the 3 libraries from §2, and `/mnt/peripheralSSD/SteamLibrary/steamapps/compatdata/516750/pfx/drive_c/users/steamuser`.
  (Run it **outside** pytest; the guard only applies to tests.)
**Acceptance:** the real check matches §2.

---

### P05: Module API, resolver, loader · branch `phase-05-modules` · needs P01
- [x] **T05.1** `src/saver/module_api.py` (§10.1).
- [x] **T05.2** `core/resolve.py` (§10.3).
- [x] **T05.3** `core/module_loader.py` (§10.4).
- [x] **T05.4** `tests/builders/fake_modules/*` + loader and resolve tests (§16.4).
- [x] **T05.5** `tests/test_layering.py` (§5.2).
**Acceptance:** a module with a syntax error, a wrong API or a duplicate id never raises from
`load_modules`, and each appears in `errors` with a precise message.

---

### P06: ES2 reader + My Summer Car module · branch `phase-06-msc` · needs P04, P05
- [x] **T06.1** `src/saver/es2.py` (§13.4).
- [x] **T06.2** `tests/builders/es2_builder.py` + es2 tests.
- [x] **T06.3** `modules/my_summer_car.py` (§13.1–13.6).
- [x] **T06.4** MSC tests (§16.4), loading the module **through the loader** from `modules/`.
- [x] **T06.5** Read-only real check (outside pytest), pasted into the commit body: load the module, call
  `locate` with a real `_HostContext`-equivalent (a minimal ad-hoc context is fine), `resolve_files` on the
  real dir (expect 6 files, `steam_autocloud.vdf` excluded), and `extract_metadata` on the **real dir read-only**
  (expect money ≈ 2736.99 or whatever the user's current save holds, plus days passed). If the numbers look
  implausible, note it in §18.
**Acceptance:** the real check prints 6 files and plausible metadata, with no exceptions.

---

### P07: Engine: backups, queries, delete, star, edit, integrity · branch `phase-07-engine` · needs P03, P06
- [x] **T07.1** `SaverService.open/close`, startup sequence (§11.1) without retention (stub that returns an
  empty decision).
- [x] **T07.2** `_HostContext` (§10.2).
- [x] **T07.3** Queries (§11.2).
- [x] **T07.4** `create_backup` (§11.3), incl. the snapshot/retry logic.
- [x] **T07.5** `delete_backup`, `update_backup`, `set_starred`, `integrity_check(clean)`.
- [x] **T07.6** `update_settings(settings)` + `reload_modules()`.
- [x] **T07.7** Tests: engine backup/misc rows of §16.4, using `make_msc_save` + fake Steam + FakePlatform.
**Acceptance:** an end-to-end test does open → backup ×3 → list → star one → delete one → close → reopen,
and the ledger state is exact.

---

### P08: Engine: restore · branch `phase-08-restore` · needs P07
- [x] **T08.1** `restore_plan` (§11.4).
- [x] **T08.2** `restore` (§11.5), incl. pre-restore, staging, mtime and partial-failure handling.
- [x] **T08.3** Tests: every engine-restore row of §16.4. Fault injection via monkeypatching `os.replace`
  (fail on the 2nd call) and `create_backup` (raise).
**Acceptance:** in the "pre-restore fails" test, the target dir's bytes and mtimes are identical before and
after (assert with a hash snapshot).

---

### P09: Retention · branch `phase-09-retention` · needs P08
- [x] **T09.1** `core/retention.py` `decide` (§12.1).
- [x] **T09.2** `SaverService.apply_retention` + wire it into startup, backup, delete, star/unstar and the
  settings change (§12.2). `retention_status()`.
- [x] **T09.3** Notices for new marks and startup purges (§12.3), surfaced via `BackupResult.warnings` and
  `startup_notices`.
- [x] **T09.4** All retention rows of §16.4 (pure + through the engine with `FrozenClock`).
**Acceptance:** the simulated 70-day test (create 12 → advance 59 days → nothing purged → advance 2 days →
exactly 2 purged, and the events are present) passes.

---

### P10: CLI · branch `phase-10-cli` · needs P09 · ends at 🧑 **Gate B**
- [x] **T10.1** `cli.py`: every command in §14, the exit-code mapping and `--json`.
- [x] **T10.2** Table formatter (pure) + tests.
- [x] **T10.3** CLI tests (§16.4).
- [x] **T10.4** Agent real-data dry run, **read-only on the save dir and with scratch data**:
  `export SAVER_DATA_DIR=/tmp/saver-agent-check` → `./saver locations my_summer_car` → `./saver backup
  my_summer_car --label agent-test` → `./saver list` → `./saver show <id> --json` → `./saver check`. Then
  `rm -rf /tmp/saver-agent-check`. **No restore.** Record the archive size and compression ratio in §18.
- [x] **T10.5** Bump the version to 0.2.0.
**Acceptance:** T10.4 succeeds. `./saver restore <id>` (without `--yes`) exits 1.

**🧑 Gate B: "Does the core really protect my save?"** (`docs/testing/GATE-B.md`. Real data, real `data/`
folder. This is the first time Saver writes to the user's data.)
| # | Action | Expected |
|---|---|---|
| B1 | `./saver locations` | Shows My Summer Car, the real path, 6 files, ~1.8 MB, the Steam Cloud warning |
| B2 | `./saver backup my_summer_car --label "gate B baseline"` | Prints the new id, size and money/days. No errors |
| B3 | `./saver backup my_summer_car` again (without playing) | Refused as a duplicate, naming B2's id (exit 1) |
| B4 | Play MSC briefly, **save in game**, quit the game. `./saver backup my_summer_car --label "after play"` | New backup; money/days reflect the new state |
| B5 | `./saver list` | Two rows, newest first, money/days columns filled |
| B6 | Start MSC, leave it at the menu. `./saver restore <B2 id> --yes` | **Refused**: "Close My Summer Car before restoring" (exit 2) |
| B7 | Quit MSC. `./saver restore <B2 id> --yes` | Restores; reports a pre-restore backup id. `./saver list` shows a Pre-restore row |
| B8 | Launch MSC and load | The game is in the **baseline** state (B2), not the B4 state |
| B9 | Quit. `./saver restore <pre-restore id> --yes` | Back to the B4 state (verify in game) |
| B10 | `./saver star <B2 id>`; `./saver list --starred` | B2 shows ★ |
| B11 | `./saver delete <B2 id> --yes` | Refused (starred). With `--force-starred` → deleted |
| B12 | Inspect `data/` in a file manager | `ledger.json` is readable; archives are in `backups/my_summer_car/default/` |
| B13 | Note any Steam Cloud prompt that appeared at B8/B9 launch | Record it in the Result column (informs §18) |

---

### P11: GUI shell (read + back up) · branch `phase-11-gui-shell` · needs Gate B · ends at 🧑 **Gate C**
- [x] **T11.1** `ui/app.py` real bootstrap (§15.1), incl. the lock-held and ledger-error dialogs.
- [x] **T11.2** `workers.py` (§15.8).
- [x] **T11.3** `formatting.py` + tests.
- [x] **T11.4** `main_window.py` layout (§15.2): toolbar (Restore/Delete/Star present but wired in P12,
  disabled with the tooltip "coming in next phase"), splitters, status bar, `QSettings` persistence.
- [x] **T11.5** `game_list.py`, `backup_table.py` (incl. the filter proxy and the star column display;
  clicking the star toggles via the service), `details_pane.py` (label/notes editing).
- [x] **T11.6** `banner.py` + the startup notices / retention / module-error banners.
- [x] **T11.7** `dialogs/backup_dialog.py` (§15.3) incl. the duplicate prompt and the "Keep forever" box.
- [x] **T11.8** GUI tests (MainWindow, table, star toggle, BackupDialog) with pytest-qt offscreen.
- [x] **T11.9** Version 0.3.0.
**Acceptance:** GUI tests are green. A manual offscreen screenshot isn't required. The agent launches
`./saver` against `SAVER_DATA_DIR=/tmp/saver-agent-check` and confirms it starts and exits cleanly (close via
timeout: `timeout 5 ./saver; echo $?` → 124 is acceptable, and no traceback appears in the log).

**🧑 Gate C: "Does the GUI look and feel right?"** (`docs/testing/GATE-C.md`)
| # | Action | Expected |
|---|---|---|
| C1 | `./saver` | The window opens sharp on the 3440×1440 display, uses the native KDE look, and shows the Gate B backups |
| C2 | Click My Summer Car | The header shows the path, size, last-saved time and Steam Cloud warning |
| C3 | Back up now → label "gate C", tick "Keep forever" | A new ★ row appears at the top; the status bar confirms |
| C4 | Back up now again immediately | Duplicate prompt; "No" aborts |
| C5 | Click ☆ on an older row, then click ★ again | It toggles both ways. The Retention column changes "Kept forever" ↔ blank |
| C6 | Edit a label/notes in the details pane, restart the app | The edits persist |
| C7 | Resize panes, close, reopen | The layout is remembered |
| C8 | Start a second `./saver` while the first is open | "Saver is already running" |
| C9 | General impression: readability, spacing, column widths | Free-form feedback → becomes fix commits |

---

### P12: GUI actions (restore, delete, settings, reload) · branch `phase-12-gui-actions` · needs Gate C · ends at 🧑 **Gate D**
- [x] **T12.1** `dialogs/restore_dialog.py` (§15.4) incl. the live game-running timer and the checkbox
  semantics.
- [x] **T12.2** `dialogs/delete_dialog.py` (§15.5) incl. starred gating and multi-select.
- [x] **T12.3** `dialogs/settings_dialog.py` (§15.6), all 4 tabs, incl. the retention preview and module
  reload.
- [x] **T12.4** Context menu + keyboard shortcuts (§15.2). Wire up the toolbar actions.
- [x] **T12.5** Retention banner actions (Show / Delete now) and the post-backup info dialog (§12.3).
- [x] **T12.6** GUI tests for RestoreDialog, DeleteDialog and Settings (§16.4).
- [x] **T12.7** Version 0.4.0.
**Acceptance:** GUI tests are green, and a full offscreen flow test passes: backup → restore (with the
checkbox) → pre-restore row appears → delete.

**🧑 Gate D: "Full GUI workflow on my real save"** (`docs/testing/GATE-D.md`)
| # | Action | Expected |
|---|---|---|
| D1 | Start MSC, open Restore… on any backup | Restore is disabled with "Close My Summer Car before restoring". Quitting the game enables it within ~2 s |
| D2 | Inspect the restore dialog | `options.txt` and `trophies.txt` are unticked; the others are ticked; differs/same badges are shown; the checkbox **"Backup current save, which will be overwritten?"** is checked |
| D3 | Restore an older backup | Success message names the pre-restore backup; the game loads the older state |
| D4 | Untick the checkbox on another restore | Inline caution shown; no pre-restore row is created |
| D5 | Delete a starred backup | Delete stays disabled until "I understand…" is ticked |
| D6 | Settings → Retention: set keep = 2 → OK | The banner says N backups will be deleted on <date>; the Marked filter shows them; starred ones are never listed |
| D7 | Banner → Show, then Delete now (confirm) | The marked backups are gone. Set keep back to 10 |
| D8 | Copy `modules/my_summer_car.py` to `/tmp/mods/msc_copy.py`, change `id`/`display_name`, add `/tmp/mods` in Settings → Modules → Reload | The new game appears in the list without a restart. Remove it and reload → it disappears |
| D9 | Settings → Steam: set a bogus override for MSC | The game shows "not found" with a hint. Clear it → found again |
| D10 | General impression | Free-form feedback |

---

### P12b: UI kit refactor · branch `phase-12b-uikit` · needs Gate D · ends at 🧑 **Gate D2**
*(Added 2026-11-01 at the user's request; see §18.)*
**Goal:** split the GUI into a reusable, app-independent `uikit` package plus thin Saver-specific components,
with **no visible or behavioral change**. The kit stays in this repo for now (extract to its own repo/package
when a second project uses it).
- [x] **T12b.1** Create `src/uikit/` (same distribution; add it to `[tool.hatch.build.targets.wheel] packages`
  with a §18 note). Rule: `uikit` imports only PySide6 + stdlib, **never `saver`**. Extend
  `tests/test_layering.py` to enforce it (and that `saver.core`/`saver.cli` never import `uikit`).
- [x] **T12b.2** Move the generic pieces into `uikit` with clean, documented APIs: `uikit.theme` (palette-derived
  tokens, font setup, button/pill/indicator/banner styles, soft selection), `uikit.workers`
  (`run_in_background`, UI-thread relay), `uikit.widgets` (`BannerArea`/`Banner`, `SectionTitle`, `PillGroup`,
  `EmptyState` overlay, `TwoLineDelegate`), `uikit.state` (`WindowState`: geometry/splitters/header persistence
  via `QSettings`), `uikit.busy` (status-bar busy/progress controller), `uikit.formatting` (sizes, dates).
- [x] **T12b.3** `uikit.actions`: an action registry. Each action is declared once (id, text, icon, shortcut,
  tooltip, `enabled_when` predicate) and placed into menu bar, toolbar and context menus from that declaration;
  one `update()` re-evaluates enabled states.
- [x] **T12b.4** Decompose `MainWindow` into Saver components: `HeaderPanel`, `FilterBar`, `BackupsView`
  (table + proxy + empty state), `ActionsController`, and one controller per flow (`BackupFlow`,
  `RestoreFlow`, `DeleteFlow`, `SettingsFlow`). `MainWindow` becomes composition and wiring (target ≤ ~200
  lines).
- [x] **T12b.5** Dialogs take plain data plus callables instead of `SaverService` where practical (e.g.
  `RestoreDialog(plan, is_running=…)`). Message/ask hooks go through one injectable `Prompter` (tests use a
  fake).
- [x] **T12b.6** Tests: unit tests for every `uikit` component (no Saver imports in those tests); all existing
  GUI tests still pass, adapted only where internals moved. Re-render the offscreen screenshots (Breeze Dark
  palette + light) and compare them with the pre-refactor ones; differences must be explained.
- [x] **T12b.7** `src/uikit/README.md`: what's in the kit, a minimal example app, theming rules. Version 0.5.0.
**Acceptance:** layering test proves `uikit` is Saver-free; full suite green (incl. `slow`); screenshots match
the pre-refactor look; `MainWindow` is a thin composition.

**🧑 Gate D2: "Nothing changed (visibly)"** (`docs/testing/GATE-D2.md`)
| # | Action | Expected |
|---|---|---|
| D2-1 | `./saver`, look around the main window and every dialog | Looks and behaves exactly as at the end of Gate D |
| D2-2 | Back up, star/unstar, edit a label, restore (with the checkbox), delete | All work as before |
| D2-3 | Menus, toolbar, context menu, shortcuts (Ctrl+B/R/D, F2, Del, F5, Ctrl+1/2/3, Ctrl+,) | All present and working |
| D2-4 | Skim `src/uikit/README.md` | Clear enough to reuse the kit in another project |

---

### P13: Polish and release · branch `phase-13-polish` · needs Gate D2 · ends at 🧑 **Gate E**
- [x] **T13.1** `adopt_orphans` (§11.10) + `./saver check --adopt-orphans` + a GUI integrity banner
  ("N untracked archives found · Import").
- [x] **T13.2** README: install, run, CLI reference, writing a module (a complete minimal example module),
  data folder layout, backing up the backups (copy `data/`), troubleshooting (lock file, ledger recovery,
  Steam Cloud), and the rules "never `git clean -x`" and "always the venv".
- [x] **T13.3** `modules/_TEMPLATE.py.txt`: a commented template for new modules (the `.txt` suffix keeps it
  from being loaded).
- [x] **T13.4** Error-message pass: every `SaverError` raised has a clear message, and a hint where actionable.
- [x] **T13.5** Log review: one INFO line per operation, no noise, no contents.
- [x] **T13.6** `installer.sh --check` green, `.venv/bin/pytest -m "slow or not slow"` green.
- [x] **T13.7** Version 1.0.0. Tag `v1.0.0` **after** Gate E passes.

**🧑 Gate E: "Release sign-off"** (`docs/testing/GATE-E.md`)
| # | Action | Expected |
|---|---|---|
| E1 | Fresh clone into a new folder → `./installer.sh` → `./saver` | Works from scratch |
| E2 | Copy the **whole** original project folder (incl. `data/`) somewhere else → `./installer.sh --recreate` there → `./saver` | All backups present and restorable (portability) |
| E3 | Delete an archive's ledger entry by hand (or remove `ledger.json` with a `.bak` present) → start | Recovery notice; data intact / orphans importable |
| E4 | Read the README "writing a module" section | Clear enough to write a second module |
| E5 | Final real-save round trip (back up → play → restore) | Works |

---

### 17.x Status board
| Phase | Status | Merged | Gate | Gate passed |
|---|---|---|---|---|
| P00 | ☑ | ☑ | A | ☑ 2026-10-31 |
| P01 | ☑ | ☑ | – | – |
| P02 | ☑ | ☑ | – | – |
| P03 | ☑ | ☑ | – | – |
| P04 | ☑ | ☑ | – | – |
| P05 | ☑ | ☑ | – | – |
| P06 | ☑ | ☑ | – | – |
| P07 | ☑ | ☑ | – | – |
| P08 | ☑ | ☑ | – | – |
| P09 | ☑ | ☑ | – | – |
| P10 | ☑ | ☑ | B | ☑ 2026-10-31 |
| P11 | ☑ | ☑ | C | ☑ 2026-11-01 |
| P12 | ☑ | ☑ | D | ☑ 2026-11-01 |
| P12b | ☑ | ☑ | D2 | ☑ 2026-11-01 |
| P13 | ☑ | ☑ | E | ☑ 2026-11-01 |

---

## 18. Notes log / open issues
*(Append-only. Format: `YYYY-MM-DD · phase · note`.)*

- 2026-10-31 · plan · `WorldDay`/`WorldTime` semantics are unverified. They're shown as "(raw)".
- 2026-10-31 · plan · Steam Cloud behavior after a restore is unverified. v1 only warns. Gate B step B13
  collects evidence.
- 2026-10-31 · plan · The gameplay effect of restoring `graveyard.txt` is unverified. It's ticked by default
  for point-in-time consistency.
- 2026-10-31 · plan · Data is project-local (`<project>/data/`) at the user's request (portability). Cost:
  `git clean -x` would destroy backups, hence rule §0.1.4. There's no `data_root` setting (it would be
  circular).
- 2026-10-31 · plan · Starred backups are exempt from **and don't count toward** keep-N. That's the planner's
  reading of "star for forever storage". Confirmed in Gate D (D6).
- 2026-10-31 · plan · The modules dir is the repo-root `modules/` (drop-in, file-path loaded), not a Python
  package.
- 2026-10-31 · plan · The host system Python has no pip module. This is fine because the venv bootstraps pip
  via ensurepip.
- 2026-10-31 · P00 · The repo was on an unborn `master` branch. Since nothing was committed yet, HEAD was
  pointed at `main` (matching §0.1.2) and a baseline commit of plan/prototype/.gitignore was made there. A
  repo-local git identity (`user.name al`) was set because none was configured.
- 2026-10-31 · P00 · `pyproject.toml` deviation: added `[tool.ruff.format] exclude = ["*.md"]`. ruff 0.17
  formats Python code blocks inside Markdown, so `ruff format .` (run after every task, §0.2) rewrote the
  code samples in `plan.md`. Lint rules are unchanged.
- 2026-10-31 · P01 · `FileEntry`, `Retention` and `Event` also carry an `extra` dict (not only
  `BackupRecord` and the ledger top level), so unknown keys at every level survive a round trip. Additive;
  the serialized shape is unchanged when `extra` is empty.
- 2026-10-31 · P04 · T04.6 real check listed 2 libraries, not 3: library `"1"`
  (`/run/media/al/5367c199-…/SteamLibrary`) is on a drive that isn't mounted, so it's correctly skipped
  (only existing dirs are kept). The MSC Proton user dir matched §2 exactly.
- 2026-10-31 · P05 · The loader compiles module source with `compile()` + `exec()` instead of
  `spec.loader.exec_module()`. Reason: with the bytecode cache, an edit that keeps the file size and lands
  in the same second as the previous load was ignored on reload (stale `.pyc`). This also keeps
  `__pycache__/` out of drop-in folders. Module naming, `sys.modules` handling and errors follow §10.4.
- 2026-10-31 · P05 · `resolve_files` keeps the §10.3 `(files, warnings)` signature. Missing required
  patterns come from a separate `missing_required(module, files)`. Include patterns are matched with
  `PurePosixPath.full_match`, so `*` never crosses `/` and `**/` recurses (as §10.1 describes); excludes
  use `fnmatchcase` as specified. The `syntax_error` fake module is stored as `syntax_error.py.txt` (so ruff
  doesn't parse it) and copied to `.py` by the tests.
- 2026-10-31 · P07 · **Isolation incident (fixed).** A draft engine test called `monkeypatch.undo()`,
  which also undid the autouse isolation env. The reopened service then wrote `data/.lock` and
  `data/logs/saver.log` (two INFO lines) into the real repo `data/`, which was otherwise empty. No
  user data existed or was affected. The agent removed exactly those two leaked files. Hardening: (1) a
  session-scoped autouse fixture sets `SAVER_DATA_DIR`/`SAVER_TEST_FORBIDDEN`/… at the process level, so
  undoing per-test patches falls back to scratch values (tested); (2) `setup_logging` and `data_root()`
  (when it has to create the dir) now call `guard_write`; (3) tests must never call `monkeypatch.undo()`.
- 2026-10-31 · P07 · The archive manifest also omits `archive_size` (besides `retention`, `starred`,
  `starred_at`), because the size isn't known until the archive is written. `adopt_orphans` (P13) will take
  it from the file's size.
- 2026-10-31 · P07 · `SaverService` adds a few small helpers the UI/CLI need: `archive_path/exists`,
  `get_module`, `module_dirs`, `steam_roots/libraries`, `retention_message`. Startup notices carry an
  `action` key (`module_errors`, `missing`, `adopt`, `purged`, `retention`) and `details`.
- 2026-10-31 · P08 · Bookkeeping fix: the agent's commit helper didn't word-split multi-task lists under
  zsh, so P01–P07 tasks committed in groups weren't ticked. The code for every task was committed and
  merged; this commit only ticks the missed boxes. (The P07 "feat: backups…" commit was empty because of
  this, so its code is in the neighbouring P07 commits.)
- 2026-10-31 · P10 · Real compression (T10.4, scratch data dir): the 6-file MSC save, 1,789,013 B →
  708,426 B archive (40%) at zstd level 10. The save dir listing (sizes + mtimes) was identical before and
  after. The scratch dir was in the agent scratchpad instead of `/tmp/saver-agent-check` (same intent:
  outside the repo) and was removed afterwards.
- 2026-10-31 · P10 · Pure text helpers (`human_size`, `local_time`, `relative`, `truncate`,
  `format_table`) live in `src/saver/fmt.py` so the CLI doesn't import `saver.ui`. `ui/formatting.py`
  (P11) will reuse them. `check --adopt-orphans` exists but exits 1 ("not available yet") until P13.
  Restore/delete without `--yes` are refused before the service opens (no lock taken).
- 2026-10-31 · P10/Gate B · **Backup ids are now UUID4s** (user request during Gate B). New backups get
  `str(uuid.uuid4())`. Ledger validation also accepts the legacy timestamp format, so the user's existing
  Gate B backup (`20261031T222224Z-14605e`, checked by loading a copy of the ledger) keeps working. The
  CLI resolves any unique prefix of ≥ 4 characters (`SaverService.resolve_id`, new `AmbiguousIdError`,
  exit 1). Ordering is unaffected (it uses `created_at`, then the id as a tie-break). §6.2 was updated
  accordingly.
- 2026-10-31 · Gate B · Passed. B13: no Steam Cloud prompt appeared when launching after a restore
  (Steam Cloud is enabled for MSC on this machine). The v1 warning-only approach stands.
- 2026-10-31 · P11 · GUI notes: `ui/formatting.py` reuses `saver.fmt` (adds the "31 Oct 2026 19:30" display
  format). Worker callbacks are delivered through a UI-thread `QObject` relay, so they always run on the
  UI thread. `QSortFilterProxyModel.invalidateFilter()` is deprecated in Qt 6.10+, so the filter proxy
  uses `beginFilterChange()`/`endFilterChange()`. Per T11.4 the toolbar's Restore/Star/Delete/Settings
  are disabled with "coming in the next phase"; starring works via the table's ★ column. Label/notes
  edits save on the UI thread (a short ledger write). Columns are sized to their contents on first launch;
  after that the saved header state wins. The launch check ran with `QT_QPA_PLATFORM=offscreen` so no
  window appeared on the user's desktop.
- 2026-11-01 · Gate C · C1–C8 passed. C9 feedback: make the menu more ergonomic → the user chose a
  classic menu bar (File · Backup · View · Help) listing every action with its shortcut, plus a slimmer
  toolbar (Back up now, Restore…, icon-only Refresh/Settings). Star/Unstar (Ctrl+D, acts on the
  selection) and Edit label (F2) are wired now. Restore/Delete/Settings stay disabled until P12. View
  filters use Ctrl+1/2/3 and stay in sync with the filter buttons. Re-test step C10 added to GATE-C.md.
- 2026-11-01 · Gate C · Feedback: the Retention column was blank for unstarred backups. Their lifetime is
  count-based, not dated, so Retention now shows **Safe** for them and a new **Backups left** column shows
  how many more backups (manual or pre-restore) until each is marked (`keep − position` among the
  location's unstarred backups; newest = keep). Blank for starred/marked. The tooltip uses the current
  keep/grace settings. The "Marked" filter button is renamed "Marked for deletion". C10 passed; C11 added.
- 2026-11-01 · P12 · GUI actions notes: Settings → Modules → **Reload modules** first applies the dialog
  (so newly added folders count), then reloads on the UI thread (it's fast; the service refuses while busy)
  rather than in a worker. A bogus save-dir override shows the game row as "not found" with the bogus path
  in the header. Double-clicking a not-found game opens Settings → Steam. Double-clicking a backup row opens
  Restore. "Delete now" on the retention banner asks first, then deletes the marked backups (starred ones are
  never marked). Marked backups can still be restored. Restore is disabled for backups whose archive is missing.
- 2026-11-01 · P12 · User request: show which backup is the **current** save.
  `SaverService.current_backup_id(module, location)` returns the newest backup whose restore-default files
  (game state: for MSC `defaultES2File`/`items`/`meshsave`/`graveyard`) have the same sha256 as the live files.
  Settings/trophies are ignored, so a graphics change doesn't hide the match. The table shows "● Current" +
  a bold row; the header shows "● Current save matches the backup from …" or "○ Current save isn't backed up
  yet". It's recomputed on every table refresh (hashes the live files; ~2 MB for MSC). Gate D step D11 added.
- 2026-11-01 · plan · Games with several save slots: v1 handles them by returning one `SaveLocation` per slot
  from `locate()` (each gets its own list, retention and "current" marker; no core change). Slot metadata or
  per-slot loadability would need a module API v2. Deferred until a module actually needs it.
- 2026-11-01 · P12 · **UI polish pass (user request: "a bit alpha-looking").** This deviates from §15.9
  ("no custom stylesheets beyond the banner tint"), with the user's authorization. Facts found: PySide6's
  bundled Qt runs the **Fusion** style (no Breeze plugin) but picks up the Breeze Dark palette via the portal,
  and falls back to "Sans Serif 9pt" instead of KDE's Noto Sans 10. New `ui/theme.py`: sets the KDE/Noto
  font; all colours come from the live palette (muted/faint text = text mixed toward base; accent = highlight),
  so light and dark both hold. Small local stylesheets only: primary "Back up now"/"Restore"/"Back up"
  buttons (accent fill), filter pills, banner left-edge tint, and checkbox indicators in dialogs (Fusion's are
  nearly invisible on dark; check mark = `ui/assets/check.svg`). Hierarchy: large bold game title + muted
  location, faint path, section titles (GAMES / BACKUP / FILES …), two-line games list (custom delegate),
  taller table rows, muted secondary columns, current-row tint. Copy: dates "1 Nov 2026, 05:30", "Type:
  Manual / Before restore", single compressed size (original in the tooltip), empty states. Fixes found
  on the way: a long location label forced the window wider (now wraps); closing the window while an
  operation runs now waits for it to finish; GUI tests drain background workers before teardown (a
  segfault was seen once when a failing test left a worker running).
- 2026-11-01 · P12 · Feedback "tone down the blue, it's large and harsh": selections in the games list, table
  and file lists now use `soft_accent()` (30% accent blended into the background) with normal text instead of
  the saturated highlight. Primary buttons are a light accent tint with an accent outline (no solid fill).
  Pills and the Current-row tint are lighter. The restore dialog's file column stretches (no clipping).
- 2026-11-01 · plan · **Phase P12b (UI kit refactor) added** at the user's request, scheduled after Gate D and
  before P13. The aim is a reusable, Saver-free `uikit` package (kept in-repo until a second project needs it)
  and a decomposed `MainWindow`, with no visible change, verified by Gate D2. P13 now depends on Gate D2.
- 2026-11-01 · Gate D · Passed (all steps incl. D11 current marker and D12 look). The user discovered the right-click menu and liked it; Delete stays off the toolbar.
- 2026-11-01 · P12b · UI kit refactor done. `src/uikit/` (theme, workers, busy, prompt, state, actions,
  icons, formatting, widgets: BannerArea/Banner, SectionTitle, PillGroup, EmptyState, TwoLineDelegate) has
  no Saver imports, enforced by `tests/test_layering.py` (also: core/cli/platform never import uikit;
  tests/uikit never import Saver). `pyproject.toml` wheel packages now include `src/uikit` (T12b.1). Saver UI
  = components (`GamesPanel`, `HeaderPanel`, `FilterBar`, `BackupsView`, `DetailsPane`), `ActionsController`
  (on `uikit.ActionRegistry`), `flows.py` (Backup/Restore/Delete/Settings/Edit flows over a `FlowHost` of
  callables) and `notices.py`. `MainWindow` went from 1,090 to ~300 lines (~240 code lines; plan target
  ~200, the rest is wiring + docstrings). `RestoreDialog(plan, game_name, is_running)` is now a pure view
  (`flows.restore_dialog_for(service, id)` builds it). `SettingsDialog` still takes the service (it edits
  settings, lists modules/libraries and reloads modules), kept as a pragmatic exception. Message boxes go through
  `uikit.prompt` (tests inject `RecordingPrompter`). The `uikit` logger is routed into saver.log by name
  only. `uikit.formatting` duplicates `saver.fmt`'s `human_size` on purpose (the CLI must not depend on
  the GUI kit). Verification: before/after offscreen screenshots (Breeze Dark palette + light) of the main
  window and all four dialogs: dialogs pixel-identical; main window differs only in run-specific text
  (file mtimes, random backup id, ±1 digit of an archive size). One new-test segfault (painting on a
  temporary QImage) was a test bug, fixed.
- 2026-11-01 · Gate D2 · Passed. Leftover from Gate D step D8 (fake `msc_copy` module) removed from /tmp; the stale `/tmp/mods` entry in the user's settings is left for the user to remove (agents don't edit `data/`). A missing extra module folder is skipped with a log warning, no error banner.
- 2026-11-01 · P13 · `adopt_orphans()` returns an `AdoptReport(adopted, problems)` rather than a bare
  `list[str]`, so the CLI/GUI can say what was skipped and why. Each orphan is re-validated
  (`ledger.validate_record`, now public) and `verify_archive`ed before adoption. Adopted records come back
  unstarred/active; `archive_size` is taken from the file (the manifest doesn't carry it, see P07 note).
  CLI: `check --adopt-orphans` (exit 2 only if everything failed). GUI: the "N untracked archive(s) found"
  startup banner has an **Import** button.
- 2026-11-01 · Gate E · Passed. Merged P13 and tagged `v1.0.0`. v1 is complete.
- 2026-11-01 · docs · Added `AGENTS.md` (user request): architecture, hard rules, data layout, operation walkthroughs, gotchas, and a step-by-step recipe for new game modules. `tests/test_docs.py` checks that every path it mentions exists and that its sample module test passes against `modules/_TEMPLATE.py.txt`.
- 2026-11-01 · module API · Save tweaks (user request: "a little checkbox to set WindshieldBroken from true to false", and "make sure that's a change at the module, and that modules can also implement their own unique tweaks"). `API_VERSION` 1 → 2, additive: `Tweak(tweak_id, label, description)`, `GameModule.tweaks`, `read_tweaks()`, `apply_tweaks()` (on a private copy). The loader now accepts `SUPPORTED_API_VERSIONS = (1, 2)`, so version-1 modules keep loading; it also validates tweak ids and that modules declaring tweaks implement `apply_tweaks`. On/off tweaks only for now.
- 2026-11-01 · engine · `SaverService.tweaks()` / `apply_tweaks()`: blocked while the game runs; module edits a snapshot in `data/tmp/`; host verifies via `read_tweaks`, makes a `pre_tweak` backup (failure = nothing changed), aborts if the live save changed since the snapshot, then swaps changed files in through a staging dir. New `BackupKind.PRE_TWEAK` and `EventType.TWEAK` values. The ledger schema number is unchanged (old ledgers load as before), but a ledger containing them can't be read by Saver ≤ 1.0.0.
- 2026-11-01 · es2 · `es2.set_bool(data, key, value)`: the first writer. In-place, same length, every entry with that key; raises `ES2EditError` if the key is missing or isn't exactly a bool scalar. `ES2Entry` gained `offset`.
- 2026-11-01 · module · My Summer Car 1.1.0: tweak `windshield_broken` ↔ `WindshieldBroken` in `defaultES2File.txt`. Only that bool is changed (not `WindshieldBrokenPos` or the repair-shop flags); whether the game fully un-cracks the glass from this alone needs the user's in-game check.
- 2026-11-01 · UI/CLI · "Save tweaks…" header button + Backup menu action (Ctrl+T) → checkbox dialog (`TweaksFlow`); `saver tweaks MODULE [--set id=on|off --yes]`. Saver 1.1.0.
- 2026-11-01 · UI · User request: the per-row "Backups left" table column is gone; instead the header shows one game-wide line, "Backups left: N" = max(0, keep − unstarred backups of that location), with the retention rule in its tooltip (and on the Retention cells). Hidden when no location is selected.
- 2026-11-01 · engine/UI · Fix (user report): removing a module folder didn't drop its games. `update_settings` now reloads modules when the module folders change, and the Refresh action (F5) reloads modules before re-scanning (`MainWindow.refresh_all`).
- 2026-11-01 · uikit · uikit 0.2.0: moved the remaining generic UI out of Saver: `PathList` (was settings_dialog `_PathList`), `TitleBar` + `StatusLine` (header title row, Backups left and Current lines), `dialogs.CheckListDialog` (TweaksDialog is now a thin subclass). Added `src/uikit/CHANGELOG.md` ahead of moving uikit to its own repo. No visible change in Saver.
- 2026-11-01 · uikit · uikit now has its own git repo at `/mnt/peripheralSSD/ai_core/uikit` (tag v0.2.0; own pyproject, `setup.sh` venv, layering test, CHANGELOG). Saver keeps a **vendored** copy (user's choice; no new dependency, installer unchanged): `scripts/sync-uikit.sh` mirrors `src/uikit/` + `tests/uikit/test_uikit_*.py` from `../uikit` (refuses if that repo is dirty) and writes `src/uikit/VENDORED` with the source commit. Edit uikit only in its repo.
2026-12-06 · module · My Summer Car 1.2.0 adds the `battery_flat` tweak (flat = any battery<N>Charge in items.txt below 75% of battery<N>ChargeMax; unticking sets each to its max; draining is refused). Needed a second strict ES2 writer, `es2.set_float` (same-length in-place edit), approved by the user this once. App version 1.2.0.

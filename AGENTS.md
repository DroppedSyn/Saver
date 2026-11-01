# AGENTS.md: working on Saver

This is the entry point for coding agents. It explains how Saver works, the rules that must never
be broken, and the exact procedure for adding support for a new game. Read sections 1–3 before
changing anything; for a new game, follow section 7 step by step.

Other docs: `README.md` (user guide), `plan.md` (the original design contract, phase history, and the
§18 decisions log), `src/uikit/README.md` (the reusable UI kit), `modules/_TEMPLATE.py.txt`
(commented module template).

---

## 1. Hard rules

1. **Venv only.** Use `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff` or `./saver`. Never the
   system `python3`/`pip`, never `pip install --user`, never `sudo`. Broken or missing venv:
   `./installer.sh` (or `--recreate`).
2. **The user's data is sacred.**
   - `data/` (ledger, archives, settings, logs) is gitignored and holds the user's **real backups**.
     Agents never write to, delete from, or "tidy" it. To inspect it, copy what you need into a scratch
     directory and read the copy.
   - Real game save folders (e.g. `/mnt/peripheralSSD/SteamLibrary/.../My Summer Car`) are **read-only**
     for agents. Real restores are done only by the user.
   - For manual checks against real saves, point Saver at scratch data:
     `SAVER_DATA_DIR=<scratch dir> ./saver backup my_summer_car`. Delete the scratch dir afterwards.
   - **Never** run `git clean -x` / `git clean -X` (they delete `data/`). Never `git add -f`.
3. **Tests never touch real paths.** `tests/conftest.py` has an autouse isolation fixture (per test)
   *and* a session-level safety net. Never weaken them, and **never call `monkeypatch.undo()`**
   (it would strip the isolation env; this once leaked files into `data/`). Restore individual
   patches with `monkeypatch.setattr(obj, name, original)` instead.
4. **Layering is enforced by `tests/test_layering.py`:**
   - `src/saver/core/`, `src/saver/cli.py`, `src/saver/platform/`, `src/saver/es2.py`,
     `src/saver/module_api.py` and `modules/` never import Qt.
   - `modules/*.py` import only `saver.module_api`, `saver.es2` and the standard library.
   - `src/uikit/` never imports `saver`; core/cli/platform never import `uikit`.
   - `src/uikit/` and `tests/uikit/test_uikit_*.py` are a **vendored copy** of the uikit repo
     (`../uikit`). Never edit them here: change uikit in its repo (its own venv: `./setup.sh`), bump its
     version + CHANGELOG, commit, then run `scripts/sync-uikit.sh` in Saver and commit the result.
5. **Dependencies:** runtime is `PySide6` only; dev is `pytest`, `pytest-qt`, `ruff`. Adding anything
   needs the user's OK and a note in `plan.md` §18.
6. **Git:** work on a branch (`feat-…`, `fix-…`, `module-<game>`, or `phase-NN-…` for planned phases),
   commit small logical steps with Conventional Commits (`feat(…)`, `fix(…)`, `test(…)`, `docs(…)`),
   merge into `main` with `git merge --no-ff`. Never rewrite `main`'s history; never push or add
   remotes unless asked. Commit messages end with the attribution line the harness provides.
7. **Before every commit:** `.venv/bin/ruff format . && .venv/bin/ruff check . && .venv/bin/pytest`.
   Before merging bigger changes also run `.venv/bin/pytest -m "slow or not slow"`.
8. **Ask before** changing the plan's design decisions, the module API surface, the ledger schema, or
   anything user-visible in a way the user didn't ask for. Record decisions in `plan.md` §18
   (append-only, format `YYYY-MM-DD · area · note`).

---

## 2. What Saver is

A Linux desktop app (PySide6) plus a CLI that backs up and restores game saves. A **core** owns
storage, the ledger, retention and backup/restore. **Game modules** (drop-in `.py` files in
`modules/`) tell the core where a game's saves live, which files matter, and what metadata to show.
One built-in module: **My Summer Car** (Steam app 516750, under Proton).

Entry points: `./saver` (bash launcher, runs `.venv/bin/python -m saver`) → `src/saver/__main__.py`
(venv guard) → no args: GUI (`saver.ui.app.run_gui`), any args: CLI (`saver.cli.main`).

---

## 3. Architecture

```
ui (src/saver/ui, built on src/uikit)  ─┐
cli (src/saver/cli.py)                  ─┴─►  SaverService (src/saver/core/engine.py)
                                                 ├─ settings.py · ledger.py · storage.py · retention.py
                                                 ├─ resolve.py · module_loader.py · lock.py · paths.py
                                                 └─ platform/ (linux.py, steam.py, vdf.py)
modules/*.py  ──►  saver.module_api (+ saver.es2)   (loaded by file path at startup / on reload)
```

### 3.1 Files

| Path | Role |
|---|---|
| `src/saver/module_api.py` | **The stable module surface** (`API_VERSION = 2`, loader accepts `SUPPORTED_API_VERSIONS = (1, 2)`): `GameModule`, `FileSpec`, `SaveLocation`, `MetaField`, `Tweak`, `HostContext` |
| `src/saver/es2.py` | Tolerant reader for Unity *Easy Save 2* files (`iter_entries`, `read_scalars`, `find_entry`, `read_list_count`) plus one strict writer, `set_bool` (in place, same length, raises `ES2EditError`) |
| `src/saver/core/engine.py` | `SaverService`: startup, queries, backup, restore, delete, star, edit, integrity, adopt, retention, settings, reload |
| `src/saver/core/models.py` | `BackupRecord`, `FileEntry`, `Retention`, `Event`, enums, `content_hash`, `new_backup_id` (UUID4) |
| `src/saver/core/ledger.py` | `ledger.json` load (with `.bak` recovery), atomic save, validation, migrations |
| `src/saver/core/storage.py` | `.tar.zst` archives: write (atomic), verify, read manifest, safe extract |
| `src/saver/core/resolve.py` | `FileSpec` patterns → concrete files in a save dir |
| `src/saver/core/module_loader.py` | Imports `modules/*.py` by path, validates classes, reports errors (never raises) |
| `src/saver/core/retention.py` | Pure `decide()` for keep-N / grace-period / starred |
| `src/saver/core/settings.py` | `settings.json` with per-key validation and unknown-key preservation |
| `src/saver/core/fsutil.py` | Atomic writes, hashing, the test write-guard (`guard_write`) |
| `src/saver/core/paths.py` | Where everything lives (`data_root()` = `<project>/data`, or `SAVER_DATA_DIR`) |
| `src/saver/platform/steam.py` | Steam roots → libraries (`libraryfolders.vdf`) → Proton prefix (`compatdata/<id>/pfx/...`) |
| `src/saver/platform/linux.py` | `/proc` process detection (handles Wine paths like `Z:\...\game.exe`), `xdg-open` |
| `src/saver/cli.py` | argparse CLI; exit codes 0/1/2/3 |
| `src/saver/ui/main_window.py` | Composition only; components: `games_panel`, `header_panel`, `filter_bar`, `backups_view`, `details_pane`, `actions_controller`, `flows`, `notices`, `dialogs/` |
| `src/uikit/` | Vendored app-independent PySide6 kit (theme, workers, actions, widgets, dialogs…) from the `../uikit` repo; see its README and `VENDORED` (source commit) |

### 3.2 Data on disk (`data/`, never committed)

```
data/ledger.json (+ .bak, + .corrupt-<time> if recovery happened)   all records + event history
data/settings.json                                                  user settings
data/backups/<module_id>/<location_id>/<backup_id>.tar.zst          one archive per backup
data/logs/saver.log                                                 one INFO line per operation
data/ui-state.ini   data/.lock   data/tmp/ (snapshot staging, cleaned at startup)
```
An archive is a zstd tar: `manifest.json` (the record minus retention/star/archive_size) first, then
`files/<relative path>` for each saved file.

### 3.3 How the main operations work

- **Startup** (`SaverService.open`): logging → instance lock (`flock` on `data/.lock`; a second
  instance gets `LockHeldError`, CLI exit 3) → settings → ledger (recover from `.bak` if needed, never
  silently start empty) → load modules → integrity check (clean temp leftovers, find missing/untracked
  archives) → retention → `startup_notices` for the UI banners / CLI stderr.
- **Backup** (`create_backup`): find module + location → `resolve_files` (first matching `FileSpec`
  claims a file; `exclude` wins; `required` patterns must match) → optional duplicate check
  (`content_hash` = hash of (path, sha256) pairs, mtime-independent) → **snapshot** each file into
  `data/tmp/<id>/` while hashing, retrying ×3 if size/mtime changed during the copy
  (`SaveChangingError`) → `extract_metadata` **on the snapshot** (exceptions become `meta_errors`) →
  write archive (tmp + rename + fsync) → verify → add record + event → save ledger → retention.
- **Restore** (`restore`): plan (current target folder, which files differ, blockers: game running,
  location missing, archive missing) → verify whole archive → if "back up current save" and the
  target has files: make a `pre_restore` backup (**any failure aborts with nothing changed**) → extract
  selected files into a staging dir inside the target → `os.replace` each into place, restore mtimes →
  event. Unselected files are left untouched.
- **Retention** (`retention.decide`, applied by `apply_retention`): per (module, location), the newest
  `keep` (default 10) **unstarred** backups stay; older ones are marked with `delete_after = now +
  grace_days` (default 60) and purged once that passes. Starred backups never count and are never
  purged (double-checked at purge time).
- **Crash-safety ordering:** backup writes the archive *before* the ledger; delete/purge saves the
  ledger *before* unlinking the archive. So a crash leaves at most an untracked archive, which
  `adopt_orphans()` (GUI "Import" banner / `saver check --adopt-orphans`) can re-import.
- **Save tweaks** (`apply_tweaks`): module-defined on/off edits of the live save. Blocked while the
  game runs → snapshot the save into `data/tmp/tweak-<token>/` → `module.apply_tweaks` edits that
  copy → host checks no file vanished and `read_tweaks(copy)` shows the requested values → nothing
  changed? return → `pre_tweak` backup of the live save (**failure aborts with nothing changed**) →
  abort if the live save differs from the snapshot → copy each changed file into a staging dir inside
  the target and `os.replace` it into place → `tweak` event. Restoring the *Before tweak* backup undoes it.
- **"Current" marker** (`current_backup_id`): newest backup whose `restore_default=True` files hash
  equal to the live save (settings-type files are ignored).

### 3.4 Ids, times, formats

Backup ids are lowercase UUID4 (legacy `20261031T222224Z-14605e` ids from 0.2.0 still load). The CLI
accepts any unique ≥4-character prefix (`SaverService.resolve_id`). Timestamps are ISO-8601 UTC with
`Z`, produced via `core/clock.py` (`iso`, `parse_iso`); never naive datetimes. Every time-dependent
function takes a `Clock` (tests use `FrozenClock`).

---

## 4. Commands

```sh
./installer.sh [--recreate|--no-dev|--check|--desktop|--uninstall-desktop]
./saver                       # GUI
./saver --help                # CLI (modules, locations, list, show, backup, restore, star, unstar,
                              #      edit, delete, retention, check [--adopt-orphans])
.venv/bin/pytest              # fast suite (GUI tests run offscreen)
.venv/bin/pytest -m "slow or not slow"   # + installer end-to-end test
.venv/bin/ruff format . && .venv/bin/ruff check .
```

Useful env vars: `SAVER_DATA_DIR` (scratch data folder), `SAVER_STEAM_ROOTS` (`:`-separated, replaces
Steam root detection), `QT_QPA_PLATFORM=offscreen` (headless GUI).

---

## 5. Tests

- Layout: `tests/test_<area>.py` for core/CLI, `tests/gui/` (pytest-qt, marked `gui`), `tests/uikit/`
  (kit only, no Saver imports), `tests/test_installer.py` (`slow`), `tests/test_docs.py` (README
  examples must keep working).
- Builders in `tests/builders/`: `fake_steam.make_steam_root()` (Steam root + libraries + Proton
  prefixes in tmp), `env.make_env()` (fake Steam + synthetic MSC save + `FakePlatform` + `FrozenClock`,
  `env.open()` returns a `SaverService`), `es2_builder.ES2Writer`/`make_msc_save()`,
  `records.make_record()`, `tars.craft()` (malicious archives), `modules.stage_modules()`
  (fake modules from `tests/builders/fake_modules/`), `context.SimpleContext` (a `HostContext` for
  module tests).
- Fixtures: `fake_platform` (set `.running` to simulate a running game; `.opened` records open-folder
  calls). GUI tests: `make_window()` injects a `RecordingPrompter` (`w.messages`, `w.prompter.answers`).
- **No real save bytes are ever committed.** Build synthetic saves in code.
- No `time.sleep` in tests (use `FrozenClock`, patch `engine._sleep`); use `qtbot.waitUntil` for async
  GUI work. Keep `QPainter` targets alive while painting (a temporary `QImage` segfaults).

---

## 6. Gotchas learned the hard way

- `ruff format` also formats code blocks inside Markdown; `pyproject.toml` excludes `*.md` from
  formatting. Keep it that way (`plan.md` must stay as written).
- The module loader compiles module source itself (no `.pyc`), so edited modules reload reliably.
- PySide6 wheels run Qt's **Fusion** style with the desktop's colours (Breeze Dark on the user's
  machine). Derive colours from the palette (`uikit.theme`), keep accents subtle, and remember
  Fusion's checkboxes need `theme.indicator_css()` to be visible on dark.
- Long single-line labels force window width; let them wrap (`setWordWrap`, `QSizePolicy.Ignored`).
- My Summer Car rewrites `defaultES2File.txt` when it's merely launched/quit, so "● Current" can vanish
  without the user saving. That's correct behaviour.
- The user's shell is **fish** (scripts for the user should be fish-compatible); the agent's Bash tool
  may be zsh: quote/word-split carefully (`${=var}` in zsh).
- Qt `clicked` passes a `checked` bool; wrap callbacks (`lambda _checked=False: cb()`).

---

## 7. Adding a module for a new game

Goal: one new file `modules/<game_id>.py`, one test file `tests/test_<game_id>.py`, optionally a
synthetic-save builder in `tests/builders/`, a README line, and a read-only check against the real
save if the game is installed. **No core changes**. If you think you need one, stop and ask.

### 7.1 Research first (read-only)

1. Find the game's **save folder** and list it (`ls -la`). Typical places:
   - Proton/Steam: `<library>/steamapps/compatdata/<appid>/pfx/drive_c/users/steamuser/` +
     `AppData/LocalLow/<Studio>/<Game>/`, `AppData/Roaming/<Game>/`, `Documents/My Games/<Game>/`,
     `Saved Games/<Game>/`.
   - Native Linux: `~/.local/share/<Game>/`, `~/.config/<game>/`, `~/.local/share/Steam/userdata/<id>/<appid>/remote/`.
   Find the Steam app id in `steamapps/appmanifest_<id>.acf` (`"installdir"`). Library paths come from
   `~/.local/share/Steam/steamapps/libraryfolders.vdf`.
2. Decide which files are **the save** (must be restored together), which are **progress** (e.g.
   unlocks), which are **settings** (graphics/controls: back up, but don't tick for restore by default),
   and what to **exclude** (`steam_autocloud.vdf`, caches, logs, crash dumps, lock files).
3. Find the **process name** while the game runs (`ps -eo comm,args | grep -i <game>`); for Proton it's
   the Windows `.exe` name (lowercased).
4. Optional metadata: only parse formats you can read safely; it's best-effort (`extract_metadata` may
   raise; Saver records the error and continues). For Unity Easy Save 2 files use `saver.es2`.
5. Ask the user if anything is ambiguous (which slot is "the" save, whether a file matters).

### 7.2 Write the module

Copy the template and fill it in:

```sh
cp modules/_TEMPLATE.py.txt modules/<game_id>.py
```

Checklist:

- [ ] `id` is a unique slug `^[a-z0-9_-]{1,40}$`; `display_name`, `version = "1.0.0"`;
      `steam_app_id` if it's a Steam game; `process_names` lowercased executable names.
- [ ] `include`: specific patterns first, catch-all `FileSpec("*", role="other", restore_default=False)`
      last (first match wins). Mark the essential file(s) `required=True`. Use `**/…` only if the game
      uses sub-folders.
- [ ] `exclude`: at least `steam_autocloud.vdf` for Steam Cloud games; add caches/logs.
- [ ] `locate(ctx)`: honour `ctx.override_save_dir(self.id)` first; then derive the path
      (`ctx.proton_user_dir(app_id)` for Proton, `Path.home() / …` for native). Return `[]` when the game
      isn't installed. Return a location even if the folder doesn't exist yet (Saver shows "doesn't exist
      yet"). Multiple save slots: one `SaveLocation` per slot, ids like `slot1`.
- [ ] `extract_metadata(save_dir, ctx)`: a few `MetaField(label, value, display)` entries (≤ ~6). Keys
      `money` and `days_passed` get their own table columns; others show in the details pane. Omit
      fields you can't read; never raise for a missing file.
- [ ] `validate(save_dir, ctx)`: short warnings about the live folder (e.g. "Steam Cloud is enabled").
- [ ] `restore_notices(save_dir, ctx)`: e.g. Steam Cloud advice, "quit the game completely".
- [ ] Optional `tweaks` (`Tweak(tweak_id, label, description)`) with `read_tweaks` / `apply_tweaks`:
      only for edits you understand exactly (e.g. one Easy Save 2 bool via `es2.set_bool`). Test that
      the edit changes only what it should and that missing keys raise instead of guessing.
- [ ] Imports only `saver.module_api`, `saver.es2`, stdlib. Never write to `save_dir` (except the
      private copy `apply_tweaks` receives).

### 7.3 Test it

Create `tests/test_<game_id>.py`, modelled on `tests/test_msc.py`. Load the module **through the
loader** from `modules/` and build saves synthetically:

```python
from pathlib import Path

import pytest

from saver.core.module_loader import load_modules, unload_all
from saver.core.resolve import missing_required, resolve_files
from tests.builders.context import SimpleContext
from tests.builders.fake_steam import make_steam_root
from tests.conftest import REPO

APP_ID = 123456
SUB = "AppData/LocalLow/Studio/My Game"


@pytest.fixture
def mod():
    report = load_modules([REPO / "modules"])
    assert report.errors == []
    yield report.modules["my_game"].module
    unload_all()


def make_save(d: Path) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "savegame.dat").write_bytes(b"synthetic save")   # never real save bytes
    (d / "settings.ini").write_text("[video]\nfov=90\n")
    (d / "steam_autocloud.vdf").write_text("x")
    return d


def test_locate_via_proton(mod, tmp_path):
    fs = make_steam_root(tmp_path, ["SteamLibrary"], {APP_ID: 1})
    [loc] = mod.locate(SimpleContext([fs.root]))
    assert loc.path == fs.user_dirs[APP_ID] / SUB


def test_locate_override_and_missing(mod, tmp_path):
    ctx = SimpleContext([], overrides={"my_game": str(tmp_path / "custom")})
    assert mod.locate(ctx)[0].path == tmp_path / "custom"
    assert mod.locate(SimpleContext([])) == []


def test_files(mod, tmp_path):
    files, warnings = resolve_files(mod, make_save(tmp_path / "save"))
    assert warnings == [] and missing_required(mod, files) == []
    assert {f.rel: f.spec.role for f in files} == {"savegame.dat": "save", "settings.ini": "settings"}


def test_metadata_and_bad_input(mod, tmp_path):
    d = make_save(tmp_path / "save")
    assert "save_size" in mod.extract_metadata(d, SimpleContext())
    (d / "savegame.dat").write_bytes(b"")          # malformed/empty input must not raise
    mod.extract_metadata(d, SimpleContext())
```

Also cover, as applicable: the compatdata-in-another-library layout (`compat_in=` in
`make_steam_root`), required file missing, exclusions, `validate`/`restore_notices` text, and an
end-to-end backup/restore through `SaverService` (see `tests/test_engine.py` / `tests/builders/env.py`
for the pattern; add a builder like `make_msc_save` if the format is non-trivial).

Run: `.venv/bin/ruff format . && .venv/bin/ruff check . && .venv/bin/pytest`. Note: adding a module to
`modules/` changes `tests/test_module_loader.py::test_template_is_not_loaded_from_modules_dir` (it lists
the built-in module ids). Update that set.

### 7.4 Check against the real save (read-only, if installed)

Outside pytest, with scratch data, never restoring:

```sh
SAVER_DATA_DIR=<scratch> ./saver locations <game_id>      # finds the folder? right files? warnings?
SAVER_DATA_DIR=<scratch> ./saver backup <game_id> --label agent-check
SAVER_DATA_DIR=<scratch> ./saver show <id-prefix>         # metadata plausible?
rm -rf <scratch>
```
Paste the summary into the commit message body. If numbers look implausible, note it in `plan.md` §18.

### 7.5 Finish

- [ ] Add the game to the README intro ("Game support comes from …") and, if it has quirks (Steam Cloud,
      launcher process), to Troubleshooting.
- [ ] Bump `version` in `src/saver/__init__.py` (minor for a new module) and append a §18 note.
- [ ] Commit on a `module-<game_id>` branch, merge `--no-ff`.
- [ ] Ask the user to do a real round trip (back up → play → restore) before calling it done. Agents
      never restore real saves themselves.

---

## 8. Changing other things

- **Core behaviour / ledger / archive format:** read the matching `plan.md` sections (§6 ledger, §8
  archives, §11 engine, §12 retention) first. Schema changes need `CURRENT_SCHEMA` + a migration in
  `ledger.MIGRATIONS` + a test; never break loading existing ledgers (the user has real data).
- **Module API (`module_api.py`):** changing its surface means bumping `API_VERSION` (which makes
  existing modules fail validation) and is the user's decision.
- **GUI:** add behaviour as a flow (`ui/flows.py`) or component, keep `MainWindow` as wiring, declare
  actions once in `ui/actions_controller.py`, route message boxes through the prompter. Generic widgets
  go into uikit (in the `../uikit` repo, then `scripts/sync-uikit.sh`; no Saver imports). Check the look by rendering offscreen with a Breeze Dark
  palette; the user prefers subtle blue accents over large solid fills.
- **User-facing gates:** for anything the user will feel (restores, UI changes), write a short test
  script in `docs/testing/` (Step / Action / Expected / Result) and ask the user to run it, as in
  `plan.md` §0.4.

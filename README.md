# Saver

Back up and restore game saves on Linux. Saver keeps compressed snapshots of a game's save folder,
labels them with what it can read from the save (money, days played, …), and restores any of them,
file by file, after first backing up whatever it's about to overwrite. Modules can also offer
**save tweaks**: small, safe edits of the current save (e.g. repairing My Summer Car's windshield or charging a flat car battery).

Game support comes from small drop-in **modules**. The built-in one supports **My Summer Car** (Steam,
running under Proton).

- [Install](#install) · [Run](#run) · [Using the app](#using-the-app) · [Command line](#command-line)
- [Writing a module](#writing-a-module) · [Where your data lives](#where-your-data-lives)
- [Troubleshooting](#troubleshooting) · [Rules](#rules) · [Development](#development)

## Install

Requirements: Linux, Python **3.14+** with `venv` (on Arch/CachyOS: `sudo pacman -S python`).

```sh
./installer.sh
```

This creates a project-local virtual environment in `.venv/` and installs Saver (and PySide6) into it.
It never installs system packages and never touches your `data/` folder.

| Flag | What it does |
|---|---|
| `--recreate` | delete and rebuild `.venv/` (e.g. after a Python upgrade). `data/` is untouched |
| `--no-dev` | runtime dependencies only (no test tools) |
| `--check` | run the test suite after installing |
| `--desktop` | add a "Saver" entry to your application launcher |
| `--uninstall-desktop` | remove that launcher entry |

## Run

```sh
./saver            # the app
./saver --help     # the command line
```

`./saver` works from any directory and needs no venv activation. Only one Saver runs at a time: while
the app is open, command-line commands are refused (exit code 3).

## Using the app

- **Games** (left): every game a module found, with its backup count. A grey/orange "Save folder not
  found" row means the save folder couldn't be located; double-click it to set a path in Settings → Steam.
- **Header**: the save folder, its size, when the game last saved, **Backups left** (how many more
  backups fit before each new one marks the oldest unstarred backup for deletion; starred ones don't
  count), and whether the current save is backed up (**● Current save matches …** or
  **○ Current save isn't backed up yet**).
- **Backups table**: newest first. Click **☆** to star a backup (*kept forever*). **Retention** shows
  *Safe*, *Kept forever* or *Deletes 30 Dec 2026*. Filter with **All / ★ Starred / Marked for
  deletion** or search labels and notes.
- **Details** (bottom): files, game info, and an editable label and notes (saved when you click away).
- **Right-click** a backup for Restore, Star, Edit label, Open backups folder and Delete.
- **Save tweaks…** (header button, only for games whose module offers tweaks): checkboxes that change
  the current save. My Summer Car has **Windshield broken**: untick it to repair the windshield.

| Shortcut | Action |
|---|---|
| Ctrl+B | Back up now |
| Ctrl+R | Restore the selected backup (or double-click it) |
| Ctrl+D | Star / unstar the selection |
| Ctrl+T | Save tweaks for the selected game |
| F2 | Edit the selected backup's label |
| Del | Delete the selection |
| F5 | Refresh (also reloads game modules) |
| Ctrl+1 / 2 / 3 | Show all / starred / marked for deletion |
| Ctrl+, | Settings |

**Restoring** shows each file with *differs / same / new* compared with your current save; the usual
game-state files are ticked, settings-like files (e.g. My Summer Car's `options.txt`, `trophies.txt`)
are not. **"Backup current save, which will be overwritten?"** is ticked by default: Saver then makes a
*Before restore* backup first, so a restore can always be undone. Restoring is blocked while the game
is running.

**Save tweaks** change the save on disk, so quit the game first (Saver blocks tweaks while it runs;
the game would overwrite the change when it saves). Saver always makes a *Before tweak* backup first,
so restoring that backup undoes the tweak. The game module does the edit on a private copy, Saver checks
the result, and only then replaces the changed files.

**Retention**: Saver keeps the newest **10** unstarred backups per game. Older ones are *marked* and
deleted automatically **60 days** later; a banner warns you while any are marked (**Show** / **Delete
now**). Starred backups are never deleted automatically and don't count toward the 10. Both numbers are
in Settings → Retention.

## Command line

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
./saver [-v] tweaks MODULE [--location ID] [--set TWEAK=on|off ...] [--yes] [--json]
```

- Wherever a `BACKUP_ID` is expected, any unique prefix of 4+ characters works (`./saver show 3f2a`).
- `backup` refuses an identical copy of the newest matching backup unless `--allow-duplicate`.
- `restore` without `--files` restores the default files; `--all-files` restores everything. It backs
  up the current save first unless `--no-backup-current`. `restore` and `delete` need `--yes`.
- `check` reports missing and untracked archives and cleans leftovers; `--adopt-orphans` imports
  untracked archives back into the ledger.
- `tweaks` lists a game's save tweaks and their current values; `--set windshield_broken=off --yes` (or `battery_flat=off` to charge every car battery to full)
  changes the save (after a *Before tweak* backup). Refused while the game runs.
- `--json` prints machine-readable output. `-v` logs to stderr.
- Exit codes: **0** ok · **1** user error (bad arguments, not found, refused, duplicate, starred) ·
  **2** operation failed (storage, integrity, restore, game running) · **3** another Saver is running.

Example session:

```sh
./saver locations                                    # where are my saves?
./saver backup my_summer_car --label "before the rally"
./saver list
./saver restore 3f2a --yes                           # restores defaults, backs up current first
```

## Writing a module

A module is one Python file in `modules/` that tells Saver where a game's saves are, which files matter,
and (optionally) what to read from them. Start from the commented template:

```sh
cp modules/_TEMPLATE.py.txt modules/my_game.py
```

Then edit it and press **Refresh** (F5) or **Settings → Modules → Reload modules** (or restart
Saver). Adding or removing a module folder in Settings takes effect when you press OK. If the file has a
problem, Saver shows the exact error in a banner and in the Modules tab; it never crashes because of a
module.

A complete minimal module:

```python
from pathlib import Path

from saver.module_api import FileSpec, GameModule, HostContext, MetaField, SaveLocation


class MyGame(GameModule):
    id = "my_game"                      # unique slug: [a-z0-9_-], ≤ 40 chars
    display_name = "My Game"
    version = "1.0.0"
    steam_app_id = 123456               # optional; enables ctx.proton_user_dir()
    process_names = ("mygame.exe",)     # restores are blocked while one of these runs

    # First matching pattern wins: specific files first, catch-all "*" last.
    include = (
        FileSpec("savegame.dat", role="save", required=True),
        FileSpec("settings.ini", role="settings", restore_default=False),
        FileSpec("*", role="other", restore_default=False),
    )
    exclude = ("steam_autocloud.vdf",)

    def locate(self, ctx: HostContext) -> list[SaveLocation]:
        override = ctx.override_save_dir(self.id)          # Settings → Steam override
        if override:
            return [SaveLocation("default", override, "Custom path (override)")]
        user = ctx.proton_user_dir(self.steam_app_id)      # …/compatdata/<id>/pfx/drive_c/users/steamuser
        if user is None:
            return []                                      # game not installed
        return [SaveLocation("default", user / "AppData/LocalLow/Studio/My Game", "Proton prefix")]

    def extract_metadata(self, save_dir: Path, ctx: HostContext) -> dict[str, MetaField]:
        size = (save_dir / "savegame.dat").stat().st_size  # runs on a snapshot copy; may raise
        return {"save_size": MetaField("Save size", size, f"{size:,} bytes")}
```

Reference (`saver.module_api`, API version 2; version-1 modules still load):

| Piece | Meaning |
|---|---|
| `FileSpec(pattern, role, required, restore_default, description)` | Which files to back up. `*` stays in the save folder; `**/…` reaches into sub-folders |
| `SaveLocation(location_id, path, display_name)` | One save folder. Return several (e.g. `slot1`, `slot2`) for games with separate save slots; each gets its own list and retention |
| `MetaField(label, value, display)` | One fact shown in the table/details (money, day, level, …) |
| `locate(ctx)` | **Required.** Where the saves are; `[]` if the game isn't installed |
| `extract_metadata(save_dir, ctx)` | Optional facts about a snapshot |
| `validate(save_dir, ctx)` | Optional warnings about the live save folder (shown in the header) |
| `restore_notices(save_dir, ctx)` | Optional warnings in the restore dialog |
| `tweaks = (Tweak(tweak_id, label, description), …)` | Optional on/off edits the user can apply to the current save (shown as checkboxes) |
| `read_tweaks(save_dir, ctx)` | With tweaks: `{tweak_id: bool}` read from the save (leave out what you can't read) |
| `apply_tweaks(save_dir, changes, ctx)` | With tweaks: edit the files in `save_dir` (a private copy) so each tweak has its new value; raise if you can't. For Easy Save 2 bools: `es2.set_bool(data, key, value)` |
| `ctx.override_save_dir(id)`, `ctx.proton_user_dir(app_id)`, `ctx.steam_libraries()`, `ctx.log` | What Saver offers modules |

Rules: import only `saver.module_api` (and `saver.es2` for Unity *Easy Save 2* games, e.g.
`es2.read_scalars(data)`) plus the standard library; never write to the save folder (`apply_tweaks`
only ever gets a private copy; Saver puts the result in place). Files starting
with `_` or `.` aren't loaded. Extra module folders can be added in Settings → Modules.

## Where your data lives

Everything is inside the project folder, so copying the folder copies everything:

```
data/
├── ledger.json            # every backup's metadata and an event history (plus ledger.json.bak)
├── settings.json          # your settings
├── backups/<module>/<location>/<backup-id>.tar.zst   # one compressed archive per backup
├── logs/saver.log         # one line per operation (rotated, ~1 MB × 4)
└── ui-state.ini           # window size, column widths
```

Each archive is a standard zstd-compressed tar containing `manifest.json` plus the saved files, so it can
be opened without Saver (`tar --zstd -tf …`).

**Backing up your backups:** copy the whole `data/` folder somewhere safe (another disk, cloud storage).
To move Saver to another computer, copy the whole project folder and run `./installer.sh --recreate`
there.

## Troubleshooting

| Problem | What to do |
|---|---|
| "Saver GUI is running (pid N)" / "Saver is already running" | Another Saver holds `data/.lock`. Close it. If none is running, the lock is released automatically (it's an OS file lock), so just try again |
| "ledger.json was unreadable; restored from backup copy" | Saver recovered from `ledger.json.bak`. The damaged file is kept as `ledger.json.corrupt-<time>` for inspection |
| Both ledger copies unreadable | Saver refuses to start rather than start empty. Restore `data/` from your own copy, or move the broken files aside and use `./saver check --adopt-orphans` to rebuild the list from the archives |
| "N untracked archive(s) found" | Archives exist that the ledger doesn't list (e.g. after a crash or a hand-edited ledger). Click **Import** in the banner, or run `./saver check --adopt-orphans` |
| A game shows "Save folder not found" | Settings → Steam: add your Steam folder, or set a save-folder override for that game |
| Restore is greyed out / "Close the game before restoring" | The game (or its launcher process) is still running. Quit it completely |
| Steam Cloud | If Steam Cloud is on for the game, Steam may sync or report a conflict after a restore. If the old save reappears, disable Steam Cloud for the game (Steam → Properties → General) and restore again |
| "Unexpected error, see data/logs/saver.log" | The log has the details; please keep it when reporting the problem |
| Saver won't start after a Python upgrade | `./installer.sh --recreate` |

## Rules

- **Always use the venv.** Run things through `./saver`, `.venv/bin/python`, `.venv/bin/pytest` or
  `.venv/bin/ruff`. Never use the system `pip`, `pip install --user` or `sudo pip` for this project.
- **Never run `git clean -x` or `git clean -X`.** Your backups, ledger and settings live in the
  gitignored `data/` folder, and those commands delete them permanently.

## Development

```sh
./installer.sh --check                 # install + run tests
.venv/bin/pytest                       # fast tests
.venv/bin/pytest -m "slow or not slow" # everything, incl. the installer test
.venv/bin/ruff format . && .venv/bin/ruff check .
```

Layout: `src/saver/core` (storage, ledger, retention, engine, no Qt), `src/saver/cli.py`,
`src/saver/ui` (the app), `src/uikit` (reusable, app-independent PySide6 kit; see
[`src/uikit/README.md`](src/uikit/README.md)), `modules/` (game modules), `tests/`. The design and
history are in `plan.md`. **Coding agents: start with [`AGENTS.md`](AGENTS.md)**: how Saver works, the
rules, and a step-by-step recipe for adding a game module.

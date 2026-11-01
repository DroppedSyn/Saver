"""Command-line interface (§14). No Qt. main(argv) returns an exit code and never calls sys.exit."""

import argparse
import dataclasses
import json
import logging
import sys
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any, NoReturn

from saver import __version__
from saver.core.engine import LocationStatus, SaverService
from saver.core.errors import (
    AmbiguousIdError,
    BackupNotFoundError,
    ConfigError,
    DuplicateBackupError,
    LocationNotFoundError,
    LockHeldError,
    MissingRequiredFilesError,
    ModuleNotLoadedError,
    SaverError,
    StarredBackupError,
)
from saver.core.models import BackupKind, BackupRecord
from saver.fmt import format_table, human_size, local_time, truncate

log = logging.getLogger("saver.cli")

EXIT_OK, EXIT_USER, EXIT_FAILED, EXIT_LOCKED = 0, 1, 2, 3
USER_ERRORS = (
    AmbiguousIdError,
    BackupNotFoundError,
    ModuleNotLoadedError,
    LocationNotFoundError,
    DuplicateBackupError,
    StarredBackupError,
    MissingRequiredFilesError,
    ConfigError,
)


class UsageError(Exception):
    """Bad command-line usage (exit 1)."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise UsageError(f"{self.format_usage().strip()}\n{self.prog}: error: {message}")


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    p = _Parser(
        prog="saver",
        description="Modular game-save backup tool. Run without arguments for the GUI.",
    )
    p.add_argument("--version", action="version", version=f"saver {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="verbose logging to stderr")
    sub = p.add_subparsers(dest="command", metavar="COMMAND", parser_class=_Parser)

    def cmd(name: str, help_text: str, json_flag: bool = False) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_text, description=help_text)
        if json_flag:
            sp.add_argument("--json", action="store_true", help="machine-readable output")
        return sp

    cmd("modules", "list loaded game modules", json_flag=True)
    sp = cmd("locations", "show save locations and their state", json_flag=True)
    sp.add_argument("module", nargs="?", metavar="MODULE")
    sp = cmd("list", "list backups (newest first)", json_flag=True)
    sp.add_argument("module", nargs="?", metavar="MODULE")
    sp.add_argument("--location", metavar="ID")
    sp.add_argument("--starred", action="store_true", help="only starred backups")
    sp.add_argument("--marked", action="store_true", help="only backups marked for deletion")
    sp = cmd("show", "show one backup in detail", json_flag=True)
    sp.add_argument("backup_id", metavar="BACKUP_ID", help="backup id (or a unique prefix of it)")
    sp = cmd("backup", "back up the current save")
    sp.add_argument("module", metavar="MODULE")
    sp.add_argument("--location", default="default", metavar="ID")
    sp.add_argument("--label", default="", metavar="TEXT")
    sp.add_argument("--notes", default="", metavar="TEXT")
    sp.add_argument("--star", action="store_true", help="keep forever")
    sp.add_argument("--allow-duplicate", action="store_true", help="back up even if identical")
    sp = cmd("restore", "restore files from a backup (needs --yes)")
    sp.add_argument("backup_id", metavar="BACKUP_ID", help="backup id (or a unique prefix of it)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--files", metavar="a,b,...", help="comma-separated files to restore")
    g.add_argument("--all-files", action="store_true", help="restore every file in the backup")
    sp.add_argument(
        "--no-backup-current",
        action="store_true",
        help="don't back up the current save before overwriting it",
    )
    sp.add_argument("--yes", action="store_true", help="confirm")
    for name, text in (("star", "keep a backup forever"), ("unstar", "remove the star")):
        sp = cmd(name, text)
        sp.add_argument(
            "backup_id", metavar="BACKUP_ID", help="backup id (or a unique prefix of it)"
        )
    sp = cmd("edit", "change a backup's label or notes")
    sp.add_argument("backup_id", metavar="BACKUP_ID", help="backup id (or a unique prefix of it)")
    sp.add_argument("--label", metavar="TEXT")
    sp.add_argument("--notes", metavar="TEXT")
    sp = cmd("delete", "delete a backup (needs --yes)")
    sp.add_argument("backup_id", metavar="BACKUP_ID", help="backup id (or a unique prefix of it)")
    sp.add_argument("--yes", action="store_true", help="confirm")
    sp.add_argument("--force-starred", action="store_true", help="allow deleting a starred backup")
    cmd("retention", "show retention settings and backups marked for deletion", json_flag=True)
    sp = cmd("tweaks", "show or change a game's save tweaks (changing needs --yes)", json_flag=True)
    sp.add_argument("module", metavar="MODULE")
    sp.add_argument("--location", default="default", metavar="ID")
    sp.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="TWEAK=on|off",
        help="change a tweak (repeatable); the current save is backed up first",
    )
    sp.add_argument("--yes", action="store_true", help="confirm --set")
    sp = cmd("check", "check archives against the ledger and clean temp files")
    sp.add_argument("--adopt-orphans", action="store_true", help="import untracked archives")
    return p


# ---- helpers ---------------------------------------------------------------------------------


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, BackupRecord):
        return obj.to_dict()
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: _jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_jsonable(v) for v in obj]
    return obj


def _print_json(obj: Any) -> None:
    print(json.dumps(_jsonable(obj), indent=2, ensure_ascii=False))


def _err(prefix: str, text: str) -> None:
    print(f"{prefix}: {text}", file=sys.stderr)


def _meta(rec: BackupRecord, key: str) -> str:
    m = rec.game_meta.get(key)
    return str(m.get("display", m.get("value", ""))) if isinstance(m, dict) else ""


def _kind(rec: BackupRecord) -> str:
    return {BackupKind.PRE_RESTORE: "pre-restore", BackupKind.PRE_TWEAK: "pre-tweak"}.get(
        rec.kind, "manual"
    )


def _retention(rec: BackupRecord) -> str:
    if rec.starred:
        return "kept forever"
    if rec.is_marked:
        return f"deletes {(rec.retention.delete_after or '')[:10]}"
    return ""


def _location_json(loc: LocationStatus) -> dict[str, Any]:
    d = _jsonable(loc)
    d["files"] = [
        {
            "path": f.rel,
            "role": f.spec.role,
            "required": f.spec.required,
            "restore_default": f.spec.restore_default,
            "size": f.abs.stat().st_size,
        }
        for f in loc.files
    ]
    return d


# ---- commands --------------------------------------------------------------------------------


def _cmd_modules(svc: SaverService, a: argparse.Namespace) -> int:
    mods = svc.modules()
    errors = svc.load_errors()
    if a.json:
        _print_json({"modules": mods, "errors": [{"file": p, "error": e} for p, e in errors]})
        return EXIT_OK
    rows = [[m.id, m.display_name, m.version, str(m.source)] for m in mods]
    print(format_table(["ID", "NAME", "VERSION", "SOURCE"], rows))
    for p, e in errors:
        _err("module error", f"{p}: {e}")
    return EXIT_OK


def _cmd_locations(svc: SaverService, a: argparse.Namespace) -> int:
    mods = [svc.get_module(a.module)] if a.module else [svc.get_module(m.id) for m in svc.modules()]
    out: list[dict[str, Any]] = []
    blocks: list[str] = []
    for mod in mods:
        locs = svc.locations(mod.id)
        if not locs:
            reason = svc.module_runtime_errors.get(mod.id, "not found")
            out.append({"module_id": mod.id, "found": False, "error": reason})
            blocks.append(
                f"{mod.display_name} ({mod.id}): {reason}\n"
                "  hint: set a save-folder override in Settings → Steam"
            )
            continue
        for loc in locs:
            out.append({"found": True, **_location_json(loc)})
            lines = [f"{mod.display_name} ({mod.id}) · {loc.location_id} · {loc.display_name}"]
            lines.append(f"  path:    {loc.path}{'' if loc.exists else '  (does not exist)'}")
            if loc.exists:
                saved = local_time(loc.newest_mtime)
                lines.append(
                    f"  files:   {len(loc.files)} · {human_size(loc.total_size)}"
                    + (f" · last saved by game {saved}" if saved else "")
                )
                for f in loc.files:
                    size = human_size(f.abs.stat().st_size)
                    lines.append(f"           {f.rel:<24} {size:>10}  {f.spec.role}")
            lines.append(f"  backups: {loc.backup_count}")
            if loc.game_running:
                lines.append(f"  ! {mod.display_name} is running")
            for m in loc.missing_required:
                lines.append(f"  ! required file missing: {m}")
            lines += [f"  ! {w}" for w in loc.warnings]
            blocks.append("\n".join(lines))
    if a.json:
        _print_json(out)
    else:
        print("\n\n".join(blocks) if blocks else "No modules loaded.")
    return EXIT_OK


def _list_rows(recs: list[BackupRecord]) -> str:
    rows = [
        [
            "★" if r.starred else " ",
            r.id,
            local_time(r.created_at),
            _kind(r),
            human_size(r.archive_size),
            _meta(r, "money"),
            _meta(r, "days_passed"),
            truncate(r.label, 40),
            _retention(r),
        ]
        for r in recs
    ]
    headers = ["★", "ID", "CREATED", "KIND", "SIZE", "MONEY", "DAYS", "LABEL", "RETENTION"]
    return format_table(headers, rows, right=(4, 5, 6))


def _cmd_list(svc: SaverService, a: argparse.Namespace) -> int:
    recs = svc.backups(
        a.module,
        a.location,
        starred=True if a.starred else None,
        marked=True if a.marked else None,
    )
    if a.json:
        _print_json(recs)
    elif not recs:
        print("No backups.")
    else:
        print(_list_rows(recs))
    return EXIT_OK


def _cmd_show(svc: SaverService, a: argparse.Namespace) -> int:
    r = svc.get(a.backup_id)
    if a.json:
        d = r.to_dict()
        d["archive_exists"] = svc.archive_exists(r)
        _print_json(d)
        return EXIT_OK
    lines = [
        f"Backup {r.id}{'  ★ kept forever' if r.starred else ''}",
        f"  label:     {r.label}",
        f"  module:    {r.module_id} ({r.module_version}) · location {r.location_id}",
        f"  kind:      {_kind(r)}"
        + (f" (before restoring {r.pre_restore_for})" if r.pre_restore_for else ""),
        f"  created:   {local_time(r.created_at)}",
        f"  game save: {local_time(r.source_newest_mtime)}",
        f"  host:      {r.host} · Saver {r.app_version}",
        f"  size:      {human_size(r.total_size)} → {human_size(r.archive_size)} archived",
        f"  archive:   {svc.archive_path(r)}" + ("" if svc.archive_exists(r) else "  (MISSING)"),
        f"  source:    {r.location_path}",
    ]
    if r.is_marked:
        lines.append(f"  retention: marked, deletes {r.retention.delete_after}")
    if r.notes:
        lines.append("  notes:")
        lines += [f"    {ln}" for ln in r.notes.splitlines()]
    if r.game_meta:
        lines.append("  game:")
        lines += [
            f"    {m.get('label', k)}: {m.get('display', m.get('value'))}"
            for k, m in r.game_meta.items()
        ]
    lines += [f"  ! metadata error: {e}" for e in r.meta_errors]
    lines.append("  files:")
    lines.append(
        format_table(
            ["    PATH", "SIZE", "ROLE", "DEFAULT"],
            [
                [f"    {f.path}", human_size(f.size), f.role, "yes" if f.restore_default else "no"]
                for f in r.files
            ],
            right=(1,),
        )
    )
    print("\n".join(lines))
    return EXIT_OK


def _cmd_backup(svc: SaverService, a: argparse.Namespace) -> int:
    res = svc.create_backup(
        a.module,
        a.location,
        label=a.label,
        notes=a.notes,
        star=a.star,
        allow_duplicate=a.allow_duplicate,
    )
    for w in res.warnings:
        _err("warning", w)
    r = res.record
    ratio = f" ({r.archive_size / r.total_size:.0%})" if r.total_size else ""
    print(f"Backed up {r.id}{'  ★' if r.starred else ''}")
    print(
        f"  {r.file_count} files · {human_size(r.total_size)} → {human_size(r.archive_size)}{ratio}"
    )
    meta = " · ".join(f"{m['label']}: {m['display']}" for m in r.game_meta.values())
    if meta:
        print(f"  {meta}")
    return EXIT_OK


def _cmd_restore(svc: SaverService, a: argparse.Namespace) -> int:
    rec = svc.get(a.backup_id)
    if a.all_files:
        files = [f.path for f in rec.files]
    elif a.files:
        files = [x.strip() for x in a.files.split(",") if x.strip()]
        known = {f.path for f in rec.files}
        unknown = [f for f in files if f not in known]
        if unknown or not files:
            _err("error", f"not in this backup: {', '.join(unknown) or '(none given)'}")
            _err("hint", f"files in the backup: {', '.join(sorted(known))}")
            return EXIT_USER
    else:
        files = [f.path for f in rec.files if f.restore_default]
    res = svc.restore(a.backup_id, files, backup_current=not a.no_backup_current)
    for w in res.warnings:
        _err("warning", w)
    print(f"Restored {len(res.restored)} files from {rec.id}: {', '.join(res.restored)}")
    if res.pre_restore_id:
        print(f"Your previous save was kept as backup {res.pre_restore_id}")
    elif not a.no_backup_current:
        print("The save folder had no files, so no backup of the previous save was needed.")
    return EXIT_OK


def _cmd_star(svc: SaverService, a: argparse.Namespace) -> int:
    r = svc.set_starred(a.backup_id, a.command == "star")
    print(f"{r.id}: {'★ kept forever' if r.starred else 'unstarred'}")
    return EXIT_OK


def _cmd_edit(svc: SaverService, a: argparse.Namespace) -> int:
    if a.label is None and a.notes is None:
        raise UsageError("edit: give --label and/or --notes")
    r = svc.update_backup(a.backup_id, label=a.label, notes=a.notes)
    print(f"{r.id}: label={r.label!r}")
    return EXIT_OK


def _cmd_delete(svc: SaverService, a: argparse.Namespace) -> int:
    svc.delete_backup(a.backup_id, force_starred=a.force_starred)
    print(f"Deleted {a.backup_id}")
    return EXIT_OK


def _cmd_retention(svc: SaverService, a: argparse.Namespace) -> int:
    rs = svc.retention_status()
    if a.json:
        _print_json(rs)
        return EXIT_OK
    print(
        f"Keep the newest {rs.keep} unstarred backups per location; marked ones are deleted "
        f"{rs.grace_days} days after being marked. Starred backups are kept forever."
    )
    if rs.marked:
        print(SaverService.retention_message(rs))
        print(_list_rows(rs.marked))
    else:
        print("No backups are marked for deletion.")
    return EXIT_OK


def _parse_tweak(text: str) -> tuple[str, bool]:
    key, sep, value = text.partition("=")
    values = {"on": True, "true": True, "yes": True, "off": False, "false": False, "no": False}
    if not sep or not key.strip() or value.strip().lower() not in values:
        raise UsageError(f"tweaks: --set expects TWEAK=on|off, got {text!r}")
    return key.strip(), values[value.strip().lower()]


def _cmd_tweaks(svc: SaverService, a: argparse.Namespace) -> int:
    if a.set:
        if not a.yes:
            raise UsageError("tweaks: refusing to change the save without --yes")
        changes = dict(_parse_tweak(t) for t in a.set)
        res = svc.apply_tweaks(a.module, a.location, changes)
        if a.json:
            _print_json(res)
        elif not res.changed:
            print("Nothing to change: the save already has those values.")
        else:
            done = ", ".join(f"{k}={'on' if v else 'off'}" for k, v in res.changed.items())
            print(f"Changed {done} in {', '.join(res.files)}")
            print(f"Your previous save was kept as backup {res.pre_tweak_id}")
        return EXIT_OK
    states = svc.tweaks(a.module, a.location)
    if a.json:
        _print_json(states)
    elif not states:
        print(f"{svc.get_module(a.module).display_name} has no tweaks.")
    else:
        word = {True: "on", False: "off", None: "unavailable"}
        rows = [[t.tweak_id, word[t.value], t.label, t.description] for t in states]
        print(format_table(["TWEAK", "VALUE", "NAME", "DESCRIPTION"], rows))
    return EXIT_OK


def _cmd_check(svc: SaverService, a: argparse.Namespace) -> int:
    rep = svc.integrity_check(clean=True)
    print(f"{len(svc.backups())} backups in the ledger.")
    for bid in rep.missing_archives:
        print(f"missing archive: {bid}")
    if not a.adopt_orphans:
        for o in rep.orphans:
            print(f"untracked archive: {o}")
        if rep.orphans:
            print("hint: run 'saver check --adopt-orphans' to import untracked archives")
    if rep.cleaned_tmp:
        print(f"cleaned {rep.cleaned_tmp} temporary item(s)")
    if a.adopt_orphans:
        adopt = svc.adopt_orphans()
        for bid in adopt.adopted:
            print(f"imported: {bid}")
        for path, reason in adopt.problems:
            print(f"skipped: {path}: {reason}")
        print(f"Imported {len(adopt.adopted)} archive(s); skipped {len(adopt.problems)}.")
        return EXIT_FAILED if adopt.problems and not adopt.adopted else EXIT_OK
    if not rep.found_anything:
        print("All archives present; nothing to clean.")
    return EXIT_OK


COMMANDS: dict[str, Callable[[SaverService, argparse.Namespace], int]] = {
    "modules": _cmd_modules,
    "locations": _cmd_locations,
    "list": _cmd_list,
    "show": _cmd_show,
    "backup": _cmd_backup,
    "restore": _cmd_restore,
    "star": _cmd_star,
    "unstar": _cmd_star,
    "edit": _cmd_edit,
    "delete": _cmd_delete,
    "retention": _cmd_retention,
    "check": _cmd_check,
    "tweaks": _cmd_tweaks,
}


def main(argv: list[str]) -> int:
    """Run the CLI and return an exit code (never calls sys.exit itself)."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except UsageError as e:
        print(e, file=sys.stderr)
        return EXIT_USER
    except SystemExit as exc:  # --help / --version
        return int(exc.code or 0)
    if not args.command:
        parser.print_help()
        return EXIT_USER
    if args.command in ("restore", "delete") and not args.yes:
        _err("error", "refusing without --yes")
        return EXIT_USER
    try:
        svc = SaverService.open(lock_role="cli", verbose=args.verbose, to_stderr=True)
    except LockHeldError as e:
        _err("error", e.message)
        return EXIT_LOCKED
    except SaverError as e:
        _err("error", e.message)
        if e.hint:
            _err("hint", e.hint)
        return EXIT_FAILED
    with svc:
        for n in svc.startup_notices:
            _err("notice", n.text)
            for d in n.details[:10]:
                _err("notice", f"  {d}")
        try:
            if getattr(args, "backup_id", None):
                args.backup_id = svc.resolve_id(args.backup_id)
            return COMMANDS[args.command](svc, args)
        except UsageError as e:
            _err("error", str(e))
            return EXIT_USER
        except SaverError as e:
            _err("error", e.message)
            if e.hint:
                _err("hint", e.hint)
            if isinstance(e, LockHeldError):
                return EXIT_LOCKED
            return EXIT_USER if isinstance(e, USER_ERRORS) else EXIT_FAILED
        except Exception:
            log.exception("unexpected error in command %s", args.command)
            _err("error", f"Unexpected error, see {svc.data_dir / 'logs' / 'saver.log'}")
            return EXIT_FAILED

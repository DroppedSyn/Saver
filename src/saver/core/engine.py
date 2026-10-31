"""SaverService: the only API the UI and CLI use (§11)."""

import logging
import os
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType

import saver
from saver.core import paths
from saver.core.clock import Clock, SystemClock, iso, iso_from_timestamp
from saver.core.errors import (
    DuplicateBackupError,
    LocationNotFoundError,
    MissingRequiredFilesError,
    ModuleNotLoadedError,
    SaveChangingError,
    SaverError,
    StarredBackupError,
    StorageError,
)
from saver.core.fsutil import copy_with_hash, rmtree_quiet, sha256_file, unlink
from saver.core.ledger import Ledger
from saver.core.lock import InstanceLock
from saver.core.logging_setup import setup_logging
from saver.core.models import (
    BackupKind,
    BackupRecord,
    Event,
    EventType,
    FileEntry,
    content_hash,
    new_backup_id,
)
from saver.core.module_loader import LoadReport, load_modules, unload_all
from saver.core.resolve import STAGING_PREFIX, ResolvedFile, missing_required, resolve_files
from saver.core.retention import RetentionDecision
from saver.core.settings import Settings
from saver.core.storage import SnapshotFile, verify_archive, write_archive
from saver.module_api import GameModule, MetaField, SaveLocation
from saver.platform import get_platform
from saver.platform.base import Platform
from saver.platform.steam import library_paths, proton_user_dir, resolve_steam_roots

log = logging.getLogger("saver.engine")

LABEL_MAX = 120
NOTES_MAX = 10_000
SNAPSHOT_ATTEMPTS = 3
SNAPSHOT_RETRY_DELAY = 0.5
NOT_FOUND_HINT = "Set a path override in Settings → Steam"


def _stat(path: Path) -> os.stat_result:
    """Path.stat, indirected so tests can simulate a save changing mid-copy."""
    return Path(path).stat()


def _sleep(seconds: float) -> None:
    """time.sleep, indirected so tests don't wait."""
    time.sleep(seconds)


# ---- result types ----------------------------------------------------------------------------


@dataclass(slots=True)
class Notice:
    level: str  # "info" | "warn" | "error"
    text: str
    action: str | None = None  # UI action key, e.g. "retention", "module_errors", "adopt"
    details: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ModuleInfo:
    id: str
    display_name: str
    version: str
    source: Path
    steam_app_id: int | None


@dataclass(slots=True)
class LocationStatus:
    module_id: str
    location_id: str
    display_name: str
    path: Path
    exists: bool
    files: list[ResolvedFile]
    missing_required: list[str]
    total_size: int
    newest_mtime: str | None
    warnings: list[str]
    backup_count: int
    game_running: bool


@dataclass(slots=True)
class BackupResult:
    record: BackupRecord
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class IntegrityReport:
    missing_archives: list[str] = field(default_factory=list)  # backup ids
    orphans: list[str] = field(default_factory=list)  # archive paths relative to the data root
    cleaned_tmp: int = 0

    @property
    def found_anything(self) -> bool:
        """True if anything was found or cleaned."""
        return bool(self.missing_archives or self.orphans or self.cleaned_tmp)


@dataclass(slots=True)
class RetentionStatus:
    marked: list[BackupRecord]
    earliest_delete_after: str | None
    keep: int
    grace_days: int


# ---- host context ----------------------------------------------------------------------------


class _HostContext:
    """What a module sees of the host (§10.2)."""

    def __init__(self, settings: Settings, platform: Platform, module_id: str) -> None:
        self._settings = settings
        self._platform = platform
        self.log = logging.getLogger(f"saver.module.{module_id}")

    def steam_roots(self) -> list[Path]:
        """Configured + detected Steam roots."""
        return resolve_steam_roots(self._settings.steam_roots, self._platform)

    def steam_libraries(self) -> list[Path]:
        """All Steam library folders."""
        return library_paths(self.steam_roots())

    def proton_user_dir(self, app_id: int) -> Path | None:
        """The Proton prefix's steamuser folder for an app."""
        return proton_user_dir(app_id, self.steam_libraries())

    def override_save_dir(self, module_id: str) -> Path | None:
        """The user's save-dir override for a module, if set."""
        v = self._settings.override_save_dir(module_id)
        return Path(v).expanduser() if v else None


# ---- the service -----------------------------------------------------------------------------


class SaverService:
    """Owns settings, ledger, modules and storage. Thread-safe for mutating calls."""

    def __init__(self, *, clock: Clock, platform: Platform, lock: InstanceLock) -> None:
        self.clock = clock
        self.platform = platform
        self._lock = lock
        self._rlock = threading.RLock()
        self._busy = 0
        self.data_dir = paths.data_root()
        self._settings_path = paths.settings_path()
        self._ledger_path = self.data_dir / "ledger.json"
        self.settings = Settings()
        self.ledger = Ledger()
        self._report = LoadReport()
        self.module_runtime_errors: dict[str, str] = {}
        self.startup_notices: list[Notice] = []
        self.startup_integrity = IntegrityReport()
        self.startup_retention = RetentionDecision()

    # ---- lifecycle ---------------------------------------------------------------------------

    @classmethod
    def open(
        cls,
        clock: Clock | None = None,
        platform: Platform | None = None,
        lock_role: str = "gui",
        *,
        verbose: bool = False,
        to_stderr: bool = False,
    ) -> SaverService:
        """Run the startup sequence (§11.1) and return a ready service holding the lock."""
        started = time.monotonic()
        setup_logging(verbose=verbose, to_stderr=to_stderr)
        lock = InstanceLock(paths.lock_path(), lock_role)
        lock.acquire()
        try:
            svc = cls(clock=clock or SystemClock(), platform=platform or get_platform(), lock=lock)
            svc._startup()
        except BaseException:
            lock.release()
            raise
        log.info("opened (%s) in %.0f ms", lock_role, (time.monotonic() - started) * 1000)
        return svc

    def _startup(self) -> None:
        notices: list[Notice] = []
        self.settings, warns = Settings.load(self._settings_path)
        notices += [Notice("warn", w) for w in warns]
        self.ledger, warns = Ledger.load(self._ledger_path, self.clock)
        notices += [Notice("warn", w) for w in warns]
        self._report = load_modules(self._module_dirs())
        if self._report.errors:
            n = len(self._report.errors)
            notices.append(
                Notice(
                    "error",
                    f"{n} module file(s) failed to load",
                    "module_errors",
                    [f"{p.name}: {msg}" for p, msg in self._report.errors],
                )
            )
        self.startup_integrity = self.integrity_check(clean=True)
        if self.startup_integrity.missing_archives:
            ids = self.startup_integrity.missing_archives
            notices.append(
                Notice("warn", f"{len(ids)} backup archive(s) are missing", "missing", ids)
            )
        if self.startup_integrity.orphans:
            orphans = self.startup_integrity.orphans
            notices.append(
                Notice("warn", f"{len(orphans)} untracked archive(s) found", "adopt", orphans)
            )
        self.startup_retention = self.apply_retention()
        if self.startup_retention.purge:
            notices.append(
                Notice(
                    "info",
                    f"Deleted {len(self.startup_retention.purge)} expired backup(s)",
                    "purged",
                    list(self.startup_retention.purge),
                )
            )
        rs = self.retention_status()
        if rs.marked:
            notices.append(Notice("warn", self.retention_message(rs), "retention"))
        self.startup_notices = notices

    def close(self) -> None:
        """Release the instance lock (idempotent)."""
        self._lock.release()

    def __enter__(self) -> SaverService:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def busy(self) -> bool:
        """True while a mutating operation is running."""
        return self._busy > 0

    @contextmanager
    def _mutating(self) -> Iterator[None]:
        with self._rlock:
            self._busy += 1
            try:
                yield
            finally:
                self._busy -= 1

    # ---- helpers -----------------------------------------------------------------------------

    def _module_dirs(self) -> list[Path]:
        root = paths.project_root()
        extra = [Path(d).expanduser() for d in self.settings.extra_module_dirs]
        return [paths.builtin_modules_dir(), *[d if d.is_absolute() else root / d for d in extra]]

    def _ctx(self, module_id: str) -> _HostContext:
        return _HostContext(self.settings, self.platform, module_id)

    def _module(self, module_id: str) -> GameModule:
        lm = self._report.modules.get(module_id)
        if lm is None:
            raise ModuleNotLoadedError(f"Module {module_id} is not loaded")
        return lm.module

    def _locate(self, module: GameModule) -> list[SaveLocation]:
        try:
            locs = module.locate(self._ctx(module.id))
        except Exception as e:
            self.module_runtime_errors[module.id] = f"locate() failed: {type(e).__name__}: {e}"
            log.warning("module %s: locate() failed: %r", module.id, e)
            return []
        self.module_runtime_errors.pop(module.id, None)
        return list(locs)

    def _find_location(self, module: GameModule, location_id: str) -> SaveLocation:
        for loc in self._locate(module):
            if loc.location_id == location_id:
                if not Path(loc.path).is_dir():
                    raise LocationNotFoundError(
                        f"Save folder for {module.display_name} not found: {loc.path}",
                        hint=NOT_FOUND_HINT,
                    )
                return loc
        raise LocationNotFoundError(
            f"No save location '{location_id}' found for {module.display_name}",
            hint=NOT_FOUND_HINT,
        )

    def archive_path(self, rec: BackupRecord) -> Path:
        """Absolute path of a record's archive."""
        return self.data_dir / rec.archive

    def archive_exists(self, rec: BackupRecord) -> bool:
        """True if the record's archive file exists."""
        return self.archive_path(rec).is_file()

    def _save_ledger(self) -> None:
        self.ledger.save(self._ledger_path, self.clock)

    def _event(self, etype: EventType, backup_id: str | None, details: dict | None = None) -> None:
        self.ledger.append_event(Event(iso(self.clock.now()), etype, backup_id, details or {}))

    # ---- queries -----------------------------------------------------------------------------

    def modules(self) -> list[ModuleInfo]:
        """Loaded modules, sorted by display name."""
        out = [
            ModuleInfo(
                lm.module.id,
                lm.module.display_name,
                lm.module.version,
                lm.source,
                lm.module.steam_app_id,
            )
            for lm in self._report.modules.values()
        ]
        return sorted(out, key=lambda m: m.display_name.lower())

    def load_errors(self) -> list[tuple[Path, str]]:
        """Module files that failed to load."""
        return list(self._report.errors)

    def get_module(self, module_id: str) -> GameModule:
        """The loaded module instance (raises ModuleNotLoadedError)."""
        return self._module(module_id)

    def locations(self, module_id: str) -> list[LocationStatus]:
        """Status of every save location the module reports."""
        module = self._module(module_id)
        ctx = self._ctx(module_id)
        running = self.is_game_running(module_id)
        out: list[LocationStatus] = []
        for loc in self._locate(module):
            path = Path(loc.path)
            exists = path.is_dir()
            files, warnings = resolve_files(module, path)
            total = 0
            newest: float | None = None
            for f in files:
                try:
                    st = f.abs.stat()
                except OSError:
                    continue
                total += st.st_size
                newest = st.st_mtime if newest is None else max(newest, st.st_mtime)
            if exists:
                try:
                    warnings += list(module.validate(path, ctx))
                except Exception as e:
                    warnings.append(f"validate() failed: {type(e).__name__}: {e}")
            out.append(
                LocationStatus(
                    module_id=module_id,
                    location_id=loc.location_id,
                    display_name=loc.display_name,
                    path=path,
                    exists=exists,
                    files=files,
                    missing_required=missing_required(module, files) if exists else [],
                    total_size=total,
                    newest_mtime=iso_from_timestamp(newest) if newest is not None else None,
                    warnings=warnings,
                    backup_count=len(self.ledger.group(module_id, loc.location_id)),
                    game_running=running,
                )
            )
        return out

    def backups(
        self,
        module_id: str | None = None,
        location_id: str | None = None,
        *,
        starred: bool | None = None,
        marked: bool | None = None,
    ) -> list[BackupRecord]:
        """Backups (newest first), optionally filtered."""
        self.ledger.sort()
        return [
            r
            for r in self.ledger.backups
            if (module_id is None or r.module_id == module_id)
            and (location_id is None or r.location_id == location_id)
            and (starred is None or r.starred == starred)
            and (marked is None or r.is_marked == marked)
        ]

    def get(self, backup_id: str) -> BackupRecord:
        """One backup record."""
        return self.ledger.get(backup_id)

    def is_game_running(self, module_id: str) -> bool:
        """True if the module's game process is running."""
        module = self._module(module_id)
        if not module.process_names:
            return False
        return self.platform.is_process_running(module.process_names)

    def retention_status(self) -> RetentionStatus:
        """Marked backups (soonest deletion first) and the retention settings."""
        marked = sorted(
            (r for r in self.ledger.backups if r.is_marked and not r.starred),
            key=lambda r: (r.retention.delete_after or "", r.id),
        )
        return RetentionStatus(
            marked=marked,
            earliest_delete_after=marked[0].retention.delete_after if marked else None,
            keep=self.settings.retention.keep,
            grace_days=self.settings.retention.grace_days,
        )

    @staticmethod
    def retention_message(rs: RetentionStatus) -> str:
        """The user-facing retention banner text (§12.3)."""
        date = (rs.earliest_delete_after or "")[:10]
        return (
            f"{len(rs.marked)} backup(s) are beyond the newest {rs.keep} and will be deleted "
            f"automatically, starting {date}. Star a backup to keep it forever."
        )

    def _live_hash(self, module: GameModule, loc: SaveLocation) -> str:
        files, _ = resolve_files(module, Path(loc.path))
        entries = []
        for f in files:
            sha, size = sha256_file(f.abs)
            entries.append(FileEntry(f.rel, size, sha, "", f.spec.role, f.spec.restore_default))
        return content_hash(entries)

    def check_duplicate(self, module_id: str, location_id: str) -> BackupRecord | None:
        """The newest backup identical to the current live save, if any."""
        module = self._module(module_id)
        loc = self._find_location(module, location_id)
        h = self._live_hash(module, loc)
        for r in self.ledger.group(module_id, location_id):
            if r.content_hash == h:
                return r
        return None

    # ---- backup ------------------------------------------------------------------------------

    def create_backup(
        self,
        module_id: str,
        location_id: str = "default",
        *,
        label: str = "",
        notes: str = "",
        star: bool = False,
        kind: BackupKind = BackupKind.MANUAL,
        pre_restore_for: str | None = None,
        allow_duplicate: bool = True,
    ) -> BackupResult:
        """Snapshot, archive and record the current save (§11.3)."""
        with self._mutating():
            result = self._create_backup_locked(
                module_id,
                location_id,
                label=label,
                notes=notes,
                star=star,
                kind=kind,
                pre_restore_for=pre_restore_for,
                allow_duplicate=allow_duplicate,
            )
        decision = self.apply_retention()
        if decision.mark:
            rs = self.retention_status()
            date = min(d for _, d in decision.mark)[:10]
            result.warnings.append(
                f"{len(decision.mark)} backup(s) are now beyond the newest {rs.keep} and will be "
                f"deleted on {date}. Star a backup to keep it forever."
            )
        return result

    def _snapshot(self, files: list[ResolvedFile], snap: Path) -> list[SnapshotFile]:
        for attempt in range(1, SNAPSHOT_ATTEMPTS + 1):
            out: list[SnapshotFile] = []
            changed = False
            try:
                for f in files:
                    st1 = _stat(f.abs)
                    sha, size = copy_with_hash(f.abs, snap / f.rel)
                    st2 = _stat(f.abs)
                    if (st1.st_size, st1.st_mtime_ns) != (st2.st_size, st2.st_mtime_ns) or (
                        size != st2.st_size
                    ):
                        changed = True
                        break
                    out.append(
                        SnapshotFile(
                            f.rel,
                            snap / f.rel,
                            size,
                            sha,
                            st2.st_mtime,
                            f.spec.role,
                            f.spec.restore_default,
                        )
                    )
            except FileNotFoundError:
                changed = True
            if not changed:
                return out
            log.info("save changed during snapshot (attempt %d); retrying", attempt)
            rmtree_quiet(snap)
            if attempt < SNAPSHOT_ATTEMPTS:
                _sleep(SNAPSHOT_RETRY_DELAY)
        raise SaveChangingError(
            "The save kept changing while copying. Is the game saving right now?",
            hint="Wait until the game has finished saving (or quit it) and try again.",
        )

    def _metadata(self, module: GameModule, snap: Path) -> tuple[dict[str, dict], list[str]]:
        errors: list[str] = []
        try:
            raw = module.extract_metadata(snap, self._ctx(module.id))
        except Exception as e:
            log.warning("module %s: extract_metadata failed: %r", module.id, e)
            return {}, [repr(e)]
        if not isinstance(raw, dict):
            return {}, [f"extract_metadata returned {type(raw).__name__}, not dict"]
        meta: dict[str, dict] = {}
        for k, v in raw.items():
            valid = (
                isinstance(k, str)
                and isinstance(v, MetaField)
                and (v.value is None or isinstance(v.value, str | int | float | bool))
            )
            if not valid:
                errors.append(f"dropped invalid metadata field {k!r}")
                continue
            display = v.display if v.display is not None else str(v.value)
            meta[k] = {"label": v.label, "value": v.value, "display": display}
        return meta, errors

    def _create_backup_locked(
        self,
        module_id: str,
        location_id: str,
        *,
        label: str,
        notes: str,
        star: bool,
        kind: BackupKind,
        pre_restore_for: str | None,
        allow_duplicate: bool,
    ) -> BackupResult:
        started = time.monotonic()
        module = self._module(module_id)
        loc = self._find_location(module, location_id)
        save_dir = Path(loc.path)
        files, warnings = resolve_files(module, save_dir)
        missing = missing_required(module, files)
        if missing:
            raise MissingRequiredFilesError(
                missing, hint=f"Is this a complete {module.display_name} save? ({save_dir})"
            )
        if not files:
            raise StorageError("nothing to back up", hint=f"No matching files in {save_dir}")
        if not allow_duplicate:
            h = self._live_hash(module, loc)
            for r in self.ledger.group(module_id, location_id):
                if r.content_hash == h:
                    raise DuplicateBackupError(
                        r.id, hint="Use --allow-duplicate to create another copy anyway."
                    )
        if self.is_game_running(module_id):
            warnings.append(f"{module.display_name} is running; the save may be mid-write")

        backup_id = new_backup_id(self.clock, (r.id for r in self.ledger.backups))
        log.info("backup %s started (%s/%s, %s)", backup_id, module_id, location_id, kind)
        snap = paths.tmp_root() / backup_id
        dest: Path | None = None
        try:
            snap_files = self._snapshot(files, snap)
            meta, meta_errors = self._metadata(module, snap)
            entries = [
                FileEntry(
                    s.rel, s.size, s.sha256, iso_from_timestamp(s.mtime), s.role, s.restore_default
                )
                for s in snap_files
            ]
            now = iso(self.clock.now())
            archive_rel = f"backups/{module_id}/{location_id}/{backup_id}.tar.zst"
            rec = BackupRecord(
                id=backup_id,
                module_id=module_id,
                module_version=module.version,
                location_id=location_id,
                location_path=str(save_dir),
                kind=BackupKind(kind),
                pre_restore_for=pre_restore_for,
                label=label.strip()[:LABEL_MAX],
                notes=notes[:NOTES_MAX],
                created_at=now,
                source_newest_mtime=max((e.mtime for e in entries), default=None),
                host=socket.gethostname(),
                app_version=saver.__version__,
                archive=archive_rel,
                archive_size=0,
                total_size=sum(e.size for e in entries),
                file_count=len(entries),
                content_hash=content_hash(entries),
                files=entries,
                game_meta=meta,
                meta_errors=meta_errors,
                starred=star,
                starred_at=now if star else None,
            )
            manifest = rec.to_dict()
            for k in ("retention", "starred", "starred_at", "archive_size"):
                manifest.pop(k, None)
            dest = self.data_dir / archive_rel
            rec.archive_size = write_archive(
                dest, manifest, snap_files, self.settings.compression.level
            )
            if self.settings.verify_after_write:
                verify_archive(dest, entries)
            self.ledger.add(rec)
            duration_ms = int((time.monotonic() - started) * 1000)
            self._event(
                EventType.BACKUP,
                rec.id,
                {
                    "kind": str(rec.kind),
                    "file_count": rec.file_count,
                    "archive_size": rec.archive_size,
                    "duration_ms": duration_ms,
                },
            )
            if star:
                self._event(EventType.STAR, rec.id)
            try:
                self._save_ledger()
            except BaseException:
                self.ledger.remove(rec.id)
                self.ledger.events = [e for e in self.ledger.events if e.backup_id != rec.id]
                raise
        except BaseException:
            if dest is not None and not self.ledger.has(backup_id):
                unlink(dest)
            raise
        finally:
            rmtree_quiet(snap)
        log.info(
            "backup %s finished in %d ms: %d files, %d -> %d bytes",
            rec.id,
            duration_ms,
            rec.file_count,
            rec.total_size,
            rec.archive_size,
        )
        return BackupResult(rec, warnings)

    # ---- delete / edit / star ----------------------------------------------------------------

    def _prune_dirs(self, archive: Path) -> None:
        root = self.data_dir / "backups"
        d = archive.parent
        while d != root and d.is_relative_to(root):
            try:
                d.rmdir()
            except OSError:
                break
            d = d.parent

    def _unlink_archive(self, rec: BackupRecord) -> None:
        path = self.archive_path(rec)
        try:
            unlink(path)
        except OSError as e:
            log.warning("could not delete archive %s: %s (it will show up as an orphan)", path, e)
            return
        self._prune_dirs(path)

    def delete_backup(self, backup_id: str, *, force_starred: bool = False) -> None:
        """Delete a backup: ledger first, then the archive (§11.6)."""
        with self._mutating():
            rec = self.ledger.get(backup_id)
            if rec.starred and not force_starred:
                raise StarredBackupError(
                    f"Backup {backup_id} is starred (kept forever)",
                    hint="Unstar it first, or confirm deleting a starred backup.",
                )
            log.info("delete %s started", backup_id)
            self.ledger.remove(backup_id)
            self._event(EventType.DELETE, backup_id, {"reason": "user", "was_starred": rec.starred})
            self._save_ledger()
            self._unlink_archive(rec)
            log.info("delete %s finished", backup_id)
        self.apply_retention()

    def update_backup(
        self, backup_id: str, *, label: str | None = None, notes: str | None = None
    ) -> BackupRecord:
        """Edit a backup's label and/or notes."""
        with self._mutating():
            rec = self.ledger.get(backup_id)
            changed: list[str] = []
            if label is not None and label.strip()[:LABEL_MAX] != rec.label:
                rec.label = label.strip()[:LABEL_MAX]
                changed.append("label")
            if notes is not None and notes[:NOTES_MAX] != rec.notes:
                rec.notes = notes[:NOTES_MAX]
                changed.append("notes")
            if changed:
                self._event(EventType.EDIT, backup_id, {"fields": changed})
                self._save_ledger()
                log.info("edit %s: %s", backup_id, ", ".join(changed))
            return rec

    def set_starred(self, backup_id: str, starred: bool) -> BackupRecord:
        """Star (keep forever) or unstar a backup."""
        with self._mutating():
            rec = self.ledger.get(backup_id)
            if rec.starred == starred:
                return rec
            rec.starred = starred
            rec.starred_at = iso(self.clock.now()) if starred else None
            self._event(EventType.STAR if starred else EventType.UNSTAR, backup_id)
            self._save_ledger()
            log.info("%s %s", "star" if starred else "unstar", backup_id)
        self.apply_retention()
        return rec

    # ---- retention (wired up fully in P09) ---------------------------------------------------

    def apply_retention(self) -> RetentionDecision:
        """Apply the retention policy (§12.2)."""
        return RetentionDecision()

    # ---- integrity ---------------------------------------------------------------------------

    def integrity_check(self, *, clean: bool) -> IntegrityReport:
        """Find missing archives and orphans; optionally clean temp leftovers (§11.9)."""
        with self._mutating():
            report = IntegrityReport()
            backups = self.data_dir / "backups"
            referenced = {r.archive for r in self.ledger.backups}
            report.missing_archives = [
                r.id for r in self.ledger.backups if not self.archive_exists(r)
            ]
            if backups.is_dir():
                for p in sorted(backups.rglob("*.tar.zst")):
                    rel = p.relative_to(self.data_dir).as_posix()
                    if rel not in referenced:
                        report.orphans.append(rel)
            if clean:
                if backups.is_dir():
                    for p in backups.rglob("*.tar.zst.tmp"):
                        unlink(p)
                        report.cleaned_tmp += 1
                tmp = self.data_dir / "tmp"
                if tmp.is_dir():
                    for p in tmp.iterdir():
                        if p.is_dir() and not p.is_symlink():
                            rmtree_quiet(p)
                        else:
                            unlink(p)
                        report.cleaned_tmp += 1
                for lm in self._report.modules.values():
                    for loc in self._locate(lm.module):
                        loc_path = Path(loc.path)
                        if not loc_path.is_dir():
                            continue
                        for p in loc_path.glob(f"{STAGING_PREFIX}*"):
                            if p.is_dir() and not p.is_symlink():
                                rmtree_quiet(p)
                                report.cleaned_tmp += 1
            if report.found_anything:
                self._event(
                    EventType.INTEGRITY,
                    None,
                    {
                        "missing_archives": report.missing_archives,
                        "orphans": report.orphans,
                        "cleaned_tmp": report.cleaned_tmp,
                    },
                )
                self._save_ledger()
                log.info(
                    "integrity: %d missing, %d orphans, %d cleaned",
                    len(report.missing_archives),
                    len(report.orphans),
                    report.cleaned_tmp,
                )
            return report

    # ---- settings / modules ------------------------------------------------------------------

    def update_settings(self, new: Settings) -> RetentionDecision | None:
        """Save new settings; re-run retention if keep changed."""
        with self._mutating():
            old_keep = self.settings.retention.keep
            new = new.clone()
            new.save(self._settings_path)
            self.settings = new
            log.info("settings updated")
        if new.retention.keep != old_keep:
            return self.apply_retention()
        return None

    def reload_modules(self) -> LoadReport:
        """Re-import all module files (refused while an operation runs)."""
        if self.busy:
            raise SaverError("Cannot reload while an operation is running")
        with self._rlock:
            unload_all()
            report = load_modules(self._module_dirs())
            self._report = report
            self.module_runtime_errors.clear()
            log.info(
                "modules reloaded: %d loaded, %d errors", len(report.modules), len(report.errors)
            )
            return report

    def module_dirs(self) -> list[Path]:
        """Folders scanned for modules (built-in first)."""
        return self._module_dirs()

    def steam_roots(self) -> list[Path]:
        """Steam roots as currently configured/detected."""
        return resolve_steam_roots(self.settings.steam_roots, self.platform)

    def steam_libraries(self) -> list[Path]:
        """Steam library folders as currently configured/detected."""
        return library_paths(self.steam_roots())

"""Steam library discovery and Proton prefix resolution (§9.4)."""

import logging
import os
from pathlib import Path

from saver.platform.base import Platform
from saver.platform.vdf import parse_vdf

log = logging.getLogger("saver.steam")


def _dedupe_existing(paths: list[Path]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        try:
            if not (p / "steamapps").is_dir():
                continue
            r = p.resolve()
        except OSError:
            continue
        if r not in seen:
            seen.add(r)
            out.append(p)
    return out


def resolve_steam_roots(extra: list[str], platform: Platform) -> list[Path]:
    """Steam roots: env SAVER_STEAM_ROOTS replaces all; else settings roots + platform defaults."""
    env = os.environ.get("SAVER_STEAM_ROOTS")
    if env is not None:
        candidates = [Path(p).expanduser() for p in env.split(":") if p]
    else:
        candidates = [Path(p).expanduser() for p in extra] + platform.default_steam_roots()
    return _dedupe_existing(candidates)


def _libraries_from_vdf(root: Path) -> list[Path]:
    vdf = root / "steamapps" / "libraryfolders.vdf"
    try:
        data = parse_vdf(vdf.read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        log.warning("%s not found; using the Steam root only", vdf)
        return []
    except (OSError, ValueError) as e:
        log.warning("cannot parse %s (%s); using the Steam root only", vdf, e)
        return []
    folders = next((v for k, v in data.items() if k.lower() == "libraryfolders"), None)
    if not isinstance(folders, dict):
        log.warning("%s has no libraryfolders block; using the Steam root only", vdf)
        return []
    libs: list[Path] = []
    for value in folders.values():
        if isinstance(value, dict) and isinstance(value.get("path"), str):
            libs.append(Path(value["path"]))
        elif isinstance(value, str) and ("/" in value):  # old format: "1" "/path"
            libs.append(Path(value))
    return libs


def library_paths(steam_roots: list[Path]) -> list[Path]:
    """All Steam library folders (each root plus those in its libraryfolders.vdf), deduped."""
    candidates: list[Path] = []
    for root in steam_roots:
        candidates.append(root)
        candidates.extend(_libraries_from_vdf(root))
    return _dedupe_existing(candidates)


def find_app_install(app_id: int, libs: list[Path]) -> Path | None:
    """The library containing steamapps/appmanifest_<id>.acf."""
    for lib in libs:
        if (lib / "steamapps" / f"appmanifest_{app_id}.acf").is_file():
            return lib
    return None


def find_compatdata(app_id: int, libs: list[Path]) -> Path | None:
    """steamapps/compatdata/<id> with a pfx/, preferring the install library."""
    hits = [
        lib / "steamapps" / "compatdata" / str(app_id)
        for lib in libs
        if (lib / "steamapps" / "compatdata" / str(app_id) / "pfx").is_dir()
    ]
    if not hits:
        return None
    install = find_app_install(app_id, libs)
    if install is not None:
        for h in hits:
            if h.parents[2].resolve() == install.resolve():
                return h
    return hits[0]


def proton_user_dir(app_id: int, libs: list[Path]) -> Path | None:
    """The Proton prefix's steamuser folder for an app, if it exists."""
    cd = find_compatdata(app_id, libs)
    if cd is None:
        return None
    user = cd / "pfx" / "drive_c" / "users" / "steamuser"
    return user if user.is_dir() else None

"""Fake Steam installs in tmp dirs, shaped like the real host (§2, §16.3)."""

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class FakeSteam:
    root: Path
    libs: list[Path]
    installs: dict[int, Path] = field(default_factory=dict)
    user_dirs: dict[int, Path] = field(default_factory=dict)


def _vdf(libs: list[Path], apps_by_lib: dict[int, list[int]]) -> str:
    out = ['"libraryfolders"', "{"]
    for i, lib in enumerate(libs):
        out += [
            f'\t"{i}"',
            "\t{",
            f'\t\t"path"\t\t"{lib}"',
            '\t\t"label"\t\t""',
            '\t\t"contentid"\t\t"123456789"',
            '\t\t"totalsize"\t\t"0"',
            '\t\t"apps"',
            "\t\t{",
        ]
        out += [f'\t\t\t"{a}"\t\t"1000"' for a in apps_by_lib.get(i, [])]
        out += ["\t\t}", "\t}"]
    out.append("}")
    return "\n".join(out) + "\n"


def make_steam_root(
    tmp: Path,
    libraries: list[str] | tuple[str, ...] = ("SteamLibrary",),
    apps: dict[int, int] | None = None,
    compat_in: dict[int, int] | None = None,
    root_name: str = "steam",
    write_vdf: bool = True,
) -> FakeSteam:
    """Create a Steam root at tmp/root_name plus extra libraries at tmp/<name>.

    apps maps app id -> library index (0 = the root itself) holding the install (appmanifest).
    compat_in maps app id -> library index holding compatdata (defaults to the install library).
    """
    apps = {516750: 1} if apps is None else apps
    compat_in = compat_in or {}
    root = tmp / root_name
    libs = [root] + [tmp / name for name in libraries]
    for lib in libs:
        (lib / "steamapps" / "common").mkdir(parents=True, exist_ok=True)
    apps_by_lib: dict[int, list[int]] = {}
    fs = FakeSteam(root=root, libs=libs)
    for app_id, idx in apps.items():
        apps_by_lib.setdefault(idx, []).append(app_id)
        lib = libs[idx]
        (lib / "steamapps" / f"appmanifest_{app_id}.acf").write_text(
            f'"AppState"\n{{\n\t"appid"\t\t"{app_id}"\n\t"installdir"\t\t"Game {app_id}"\n'
            f'\t"buildid"\t\t"20171487"\n}}\n'
        )
        fs.installs[app_id] = lib
        clib = libs[compat_in.get(app_id, idx)]
        user = clib / "steamapps/compatdata" / str(app_id) / "pfx/drive_c/users/steamuser"
        user.mkdir(parents=True)
        fs.user_dirs[app_id] = user
    if write_vdf:
        (root / "steamapps" / "libraryfolders.vdf").write_text(_vdf(libs, apps_by_lib))
    return fs

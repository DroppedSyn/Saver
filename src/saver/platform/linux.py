"""Linux implementation (§9.2): Steam roots, /proc process scan, xdg-open."""

import subprocess
from collections.abc import Iterable
from pathlib import Path


def _basename(arg: str) -> str:
    return arg.replace("\\", "/").rsplit("/", 1)[-1].lower()


class LinuxPlatform:
    """Linux platform. proc_root and home are injectable for tests."""

    name = "linux"

    def __init__(self, proc_root: Path = Path("/proc"), home: Path | None = None) -> None:
        self.proc_root = Path(proc_root)
        self.home = home

    def default_steam_roots(self) -> list[Path]:
        """Existing Steam roots (native and Flatpak), deduped by resolved path."""
        home = self.home or Path.home()
        candidates = [
            home / ".local/share/Steam",
            home / ".steam/steam",
            home / ".steam/root",
            home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
        ]
        out: list[Path] = []
        seen: set[Path] = set()
        for c in candidates:
            try:
                if not (c / "steamapps").is_dir():
                    continue
                r = c.resolve()
            except OSError:
                continue
            if r not in seen:
                seen.add(r)
                out.append(c)
        return out

    def running_processes(self, names: Iterable[str]) -> list[tuple[int, str]]:
        """(pid, matched name) for processes whose cmdline arg basename or comm matches."""
        wanted = {n.lower() for n in names}
        if not wanted:
            return []
        comm_map = {n[:15]: n for n in wanted}
        found: list[tuple[int, str]] = []
        try:
            entries = list(self.proc_root.iterdir())
        except OSError:
            return []
        for d in entries:
            if not d.name.isdigit():
                continue
            match: str | None = None
            try:
                raw = (d / "cmdline").read_bytes()
            except OSError:
                raw = b""
            for arg in raw.split(b"\0"):
                if arg:
                    base = _basename(arg.decode("utf-8", "replace"))
                    if base in wanted:
                        match = base
                        break
            if match is None:
                try:
                    comm = (d / "comm").read_text(errors="replace").strip().lower()
                except OSError:
                    comm = ""
                match = comm_map.get(comm)
            if match is not None:
                found.append((int(d.name), match))
        return found

    def is_process_running(self, names: Iterable[str]) -> bool:
        """True if any process matches one of names."""
        return bool(self.running_processes(names))

    def open_folder(self, path: Path) -> None:
        """Open a folder in the desktop file manager."""
        subprocess.Popen(
            ["xdg-open", str(path)],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

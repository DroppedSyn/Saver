"""Craft (possibly malicious) zstd tar archives for storage tests."""

import io
import json
import tarfile
from pathlib import Path


def craft(path: Path, members: list[tuple[str, str, bytes | str]], manifest: bool = True) -> Path:
    """members: (name, kind, payload) where kind is 'file' | 'symlink' | 'hardlink' | 'dir'."""
    with tarfile.open(path, "w:zst", format=tarfile.PAX_FORMAT) as tar:
        if manifest:
            data = json.dumps({"id": "x"}).encode()
            info = tarfile.TarInfo("manifest.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for name, kind, payload in members:
            info = tarfile.TarInfo(name)
            if kind == "file":
                assert isinstance(payload, bytes)
                info.size = len(payload)
                tar.addfile(info, io.BytesIO(payload))
            elif kind in ("symlink", "hardlink"):
                info.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
                info.linkname = str(payload)
                tar.addfile(info)
            elif kind == "dir":
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
    return path

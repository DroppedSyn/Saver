"""Build synthetic ES2 files in exactly the §13.4 layout. No real save bytes are committed."""

import struct
from pathlib import Path

from saver import es2


def _7bit(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _str(s: str) -> bytes:
    b = s.encode("utf-8")
    return _7bit(len(b)) + b


class ES2Writer:
    def __init__(self) -> None:
        self._buf = bytearray()

    def raw(self, key: str, payload: bytes) -> ES2Writer:
        k = key.encode("utf-8")
        self._buf += bytes([es2.ENTRY_MARK, len(k)]) + k + struct.pack("<i", len(payload)) + payload
        return self

    def _scalar(self, key: str, h: bytes, value: bytes) -> ES2Writer:
        return self.raw(key, bytes([es2.SCALAR_MARK]) + h + value + bytes([es2.END_MARK]))

    def bool(self, key: str, v: bool) -> ES2Writer:
        return self._scalar(key, es2.HASH_BOOL, bytes([1 if v else 0]))

    def int(self, key: str, v: int) -> ES2Writer:
        return self._scalar(key, es2.HASH_INT, struct.pack("<i", v))

    def float(self, key: str, v: float) -> ES2Writer:
        return self._scalar(key, es2.HASH_FLOAT, struct.pack("<f", v))

    def string(self, key: str, v: str) -> ES2Writer:
        return self._scalar(key, es2.HASH_STRING, _str(v))

    def string_list(self, key: str, items: list[str]) -> ES2Writer:
        payload = (
            bytes([es2.LIST_MARK, es2.SCALAR_MARK])
            + es2.HASH_STRING
            + b"\x00"
            + struct.pack("<i", len(items))
            + b"".join(_str(s) for s in items)
            + bytes([es2.END_MARK])
        )
        return self.raw(key, payload)

    def blob(self, key: str, h: bytes, n: int) -> ES2Writer:
        return self._scalar(key, h, bytes(i % 251 for i in range(n)))

    def to_bytes(self) -> bytes:
        return bytes(self._buf)


def make_msc_save(
    d: Path,
    money: float = 2736.99,
    days: int = 1,
    world_day: int = 2,
    world_time: int = 8,
    permadeath: bool = False,
    deaths: int = 1,
    windshield_broken: bool = False,
    batteries: tuple[tuple[float, float], ...] = (),
    extra_files: tuple[str, ...] = (),
) -> Path:
    """Write a synthetic My Summer Car save folder (all 7 files) into d."""
    d.mkdir(parents=True, exist_ok=True)
    main = (
        ES2Writer()
        .blob("PlayerTransform", es2.HASH_TRANSFORM, 40)
        .float("PlayerMoney", money)
        .int("StatsDaysPassed", days)
        .int("WorldDay", world_day)
        .int("WorldTime", world_time)
        .bool("PlayerPermaDeath", permadeath)
        .blob("WindshieldBrokenPos", es2.HASH_TRANSFORM, 40)
        .bool("WindshieldBroken", windshield_broken)
        .string("PlayerName", "Teimo")
        .blob("CarColor", es2.HASH_COLOR, 16)
        .blob("CarPos", es2.HASH_VECTOR3, 12)
    )
    for i in range(200):
        main.float(f"Filler{i}", i * 1.5)
    (d / "defaultES2File.txt").write_bytes(main.to_bytes())
    items = ES2Writer()
    for i in range(50):
        items.bool(f"Item{i}Bought", i % 2 == 0).blob(f"Item{i}Transform", es2.HASH_TRANSFORM, 40)
    for n, (charge, cap) in enumerate(batteries):  # (charge, max charge) per car battery
        items.bool(f"battery{n}Installed", False).float(f"battery{n}Discharge", 0.06)
        items.float(f"battery{n}ChargeMax", cap).float(f"battery{n}Charge", charge)
    (d / "items.txt").write_bytes(items.to_bytes())
    (d / "meshsave.txt").write_bytes(
        ES2Writer()
        .blob("Mesh0", es2.HASH_MESH, 20_000)
        .blob("Mesh1", es2.HASH_MESH, 9_000)
        .to_bytes()
    )
    dates = [f"string(+ {31 - i}.10.1995)" for i in range(deaths)]
    (d / "graveyard.txt").write_bytes(ES2Writer().string_list("Deathdates", dates).to_bytes())
    (d / "trophies.txt").write_bytes(
        ES2Writer().bool("Trophy1", True).int("Trophies", 1).to_bytes()
    )
    (d / "options.txt").write_bytes(ES2Writer().int("Resolution", 3).float("FOV", 70.0).to_bytes())
    (d / "steam_autocloud.vdf").write_text('"516750"\n{\n\t"accountid"\t\t"1"\n}\n')
    for name in extra_files:
        (d / name).write_bytes(b"future file")
    return d

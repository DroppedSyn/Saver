"""My Summer Car (Steam app 516750) under Proton on Linux."""

import re
from pathlib import Path

from saver import es2
from saver.module_api import FileSpec, GameModule, HostContext, MetaField, SaveLocation, Tweak

MAIN = "defaultES2File.txt"
GRAVEYARD = "graveyard.txt"
ITEMS = "items.txt"
AUTOCLOUD = "steam_autocloud.vdf"

# tweak id -> the Easy Save 2 bool it edits in the main save file
TWEAK_KEYS = {"windshield_broken": "WindshieldBroken"}

# Car batteries live in items.txt as battery<N>Charge / battery<N>ChargeMax (floats). A battery
# counts as flat below this share of its max charge; "charging" sets it to its max.
BATTERY_TWEAK = "battery_flat"
BATTERY_FLAT_BELOW = 0.75
_BATTERY_CHARGE = re.compile(r"battery(\d+)Charge")


def _batteries(items: dict) -> dict[str, tuple[float, float]]:
    """battery<N>Charge key -> (charge, max charge), for batteries with both floats present."""
    out = {}
    for key, charge in items.items():
        m = _BATTERY_CHARGE.fullmatch(key)
        if not m:
            continue
        cap = items.get(f"battery{m.group(1)}ChargeMax")
        if isinstance(charge, float) and isinstance(cap, float) and cap > 0:
            out[key] = (charge, cap)
    return out


def _library_root(user_dir: Path) -> Path:
    """The Steam library that holds this Proton prefix (parent of the 'steamapps' folder)."""
    for p in user_dir.parents:
        if p.name == "steamapps":
            return p.parent
    return user_dir


class MySummerCar(GameModule):
    id = "my_summer_car"
    display_name = "My Summer Car"
    version = "1.2.0"
    steam_app_id = 516750
    process_names = ("mysummercar.exe",)
    SAVE_SUBDIR = Path("AppData/LocalLow/Amistech/My Summer Car")
    include = (
        FileSpec(MAIN, role="save", required=True, description="Main world/player/vehicle state"),
        FileSpec(ITEMS, role="save", required=True, description="Item state"),
        FileSpec("meshsave.txt", role="save", required=True, description="Car part mesh/damage"),
        FileSpec(GRAVEYARD, role="progress", description="Dead-character record"),
        FileSpec(
            "trophies.txt",
            role="progress",
            restore_default=False,
            description="Cumulative trophy unlocks",
        ),
        FileSpec(
            "options.txt", role="settings", restore_default=False, description="Graphics, controls"
        ),
        FileSpec("*", role="other", restore_default=False, description="Unknown/new files"),
    )
    exclude = (AUTOCLOUD, ".saver-staging-*")
    tweaks = (
        Tweak(
            "windshield_broken",
            "Windshield broken",
            "Untick to repair a cracked windshield (sets WindshieldBroken to false).",
        ),
        Tweak(
            BATTERY_TWEAK,
            "Car battery flat",
            "Ticked when a car battery is below 75% of its max charge. Untick to fully charge "
            "every car battery in items.txt (sets batteryNCharge to batteryNChargeMax).",
        ),
    )

    def locate(self, ctx: HostContext) -> list[SaveLocation]:
        """The save dir inside the game's Proton prefix (or the configured override)."""
        override = ctx.override_save_dir(self.id)
        if override:
            return [SaveLocation("default", override, "Custom path (override)")]
        user = ctx.proton_user_dir(self.steam_app_id)
        if user is None:
            return []
        lib = _library_root(user)
        return [SaveLocation("default", user / self.SAVE_SUBDIR, f"Proton prefix ({lib})")]

    def extract_metadata(self, save_dir: Path, ctx: HostContext) -> dict[str, MetaField]:
        """Money, days passed, world day/time, permadeath and graveyard entries."""
        meta: dict[str, MetaField] = {}
        main = save_dir / MAIN
        if main.is_file():
            s = es2.read_scalars(main.read_bytes())
            money = s.get("PlayerMoney")
            if isinstance(money, float | int) and not isinstance(money, bool):
                v = round(float(money), 2)
                meta["money"] = MetaField("Money", v, f"{v:,.2f} mk")
            for key, src, label in (
                ("days_passed", "StatsDaysPassed", "Days passed"),
                ("world_day", "WorldDay", "World day (raw)"),
                ("world_time", "WorldTime", "World time (raw)"),
            ):
                val = s.get(src)
                if isinstance(val, int) and not isinstance(val, bool):
                    meta[key] = MetaField(label, val, str(val))
            pd = s.get("PlayerPermaDeath")
            if isinstance(pd, bool):
                meta["permadeath"] = MetaField("Permadeath mode", pd, "Yes" if pd else "No")
        grave = save_dir / GRAVEYARD
        if grave.is_file():
            entry = es2.find_entry(grave.read_bytes(), "Deathdates")
            n = es2.read_list_count(entry.payload) if entry else None
            if n is not None:
                meta["graveyard_entries"] = MetaField("Graveyard entries", n, str(n))
        return meta

    def validate(self, save_dir: Path, ctx: HostContext) -> list[str]:
        """Warnings about the live save folder."""
        warnings = []
        if not (save_dir / MAIN).is_file():
            warnings.append("No main save file found (new game, or the character died?)")
        if (save_dir / AUTOCLOUD).exists():
            warnings.append("Steam Cloud is enabled for this game")
        return warnings

    def restore_notices(self, save_dir: Path, ctx: HostContext) -> list[str]:
        """Extra warnings for the restore dialog."""
        notices = []
        if (save_dir / AUTOCLOUD).exists():
            notices.append(
                "Steam Cloud is on. Steam may sync or flag a conflict on next launch. If the old "
                "save reappears, disable Steam Cloud for My Summer Car (Steam → Properties → "
                "General) and restore again."
            )
        notices.append("Make sure My Summer Car is fully closed (not just in the menu).")
        return notices

    def read_tweaks(self, save_dir: Path, ctx: HostContext) -> dict[str, bool]:
        """Tweak values from the save files (missing keys are left out)."""
        out: dict[str, bool] = {}
        main = save_dir / MAIN
        if main.is_file():
            s = es2.read_scalars(main.read_bytes())
            out = {tid: s[key] for tid, key in TWEAK_KEYS.items() if isinstance(s.get(key), bool)}
        items = save_dir / ITEMS
        if items.is_file():
            batteries = _batteries(es2.read_scalars(items.read_bytes()))
            if batteries:
                out[BATTERY_TWEAK] = any(
                    c < cap * BATTERY_FLAT_BELOW for c, cap in batteries.values()
                )
        return out

    def apply_tweaks(self, save_dir: Path, changes: dict[str, bool], ctx: HostContext) -> None:
        """Edit the save files (a staging copy) to match the requested tweak values."""
        changes = dict(changes)
        if BATTERY_TWEAK in changes:
            self._set_battery_flat(save_dir, changes.pop(BATTERY_TWEAK))
        if changes:
            main = save_dir / MAIN
            data = main.read_bytes()
            for tid, value in changes.items():
                data = es2.set_bool(data, TWEAK_KEYS[tid], value)
            main.write_bytes(data)

    def _set_battery_flat(self, save_dir: Path, flat: bool) -> None:
        """Charge every car battery to its max (flat=False). Draining one isn't offered."""
        if flat:
            raise es2.ES2EditError("Saver can only charge batteries, not drain them")
        items = save_dir / ITEMS
        if not items.is_file():
            raise es2.ES2EditError(f"{ITEMS} is missing")
        data = items.read_bytes()
        batteries = _batteries(es2.read_scalars(data))
        if not batteries:
            raise es2.ES2EditError("No car battery found in this save")
        for key, (_charge, cap) in batteries.items():
            data = es2.set_float(data, key, cap)
        items.write_bytes(data)

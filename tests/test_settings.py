import json
from pathlib import Path

from saver.core.settings import Settings


def test_defaults_when_missing(tmp_path: Path) -> None:
    s, w = Settings.load(tmp_path / "nope.json")
    assert w == []
    assert (s.retention.keep, s.retention.grace_days, s.compression.level) == (10, 60, 10)
    assert s.verify_after_write is True
    assert s.extra_module_dirs == [] and s.steam_roots == [] and s.module_overrides == {}


def test_invalid_values_fall_back(tmp_path: Path) -> None:
    p = tmp_path / "s.json"
    p.write_text(
        json.dumps(
            {
                "retention": {"keep": 0, "grace_days": "x"},
                "compression": {"level": 23},
                "verify_after_write": "yes",
                "extra_module_dirs": "notalist",
                "steam_roots": ["/ok"],
                "module_overrides": {"good": {"save_dir": "/a"}, "bad": 5},
            }
        )
    )
    s, w = Settings.load(p)
    assert (s.retention.keep, s.retention.grace_days, s.compression.level) == (10, 60, 10)
    assert s.verify_after_write is True
    assert s.extra_module_dirs == []
    assert s.steam_roots == ["/ok"]
    assert s.override_save_dir("good") == "/a"
    assert s.override_save_dir("bad") is None
    assert len(w) == 6
    assert any("retention.keep" in x for x in w)


def test_bool_is_not_int(tmp_path: Path) -> None:
    s, w = Settings.from_dict({"retention": {"keep": True}})
    assert s.retention.keep == 10 and w


def test_unreadable_file(tmp_path: Path) -> None:
    p = tmp_path / "s.json"
    p.write_text("{not json")
    s, w = Settings.load(p)
    assert s.retention.keep == 10 and "unreadable" in w[0]


def test_unknown_keys_preserved_and_atomic_save(tmp_path: Path) -> None:
    p = tmp_path / "s.json"
    p.write_text(
        json.dumps(
            {
                "future": {"x": 1},
                "retention": {"keep": 5, "mystery": True},
                "compression": {"level": 3, "algo": "zstd"},
            }
        )
    )
    s, w = Settings.load(p)
    assert w == [] and s.retention.keep == 5
    s.compression.level = 7
    s.save(p)
    d = json.loads(p.read_text())
    assert d["future"] == {"x": 1}
    assert d["retention"] == {"keep": 5, "grace_days": 60, "mystery": True}
    assert d["compression"] == {"level": 7, "algo": "zstd"}
    assert d["schema_version"] == 1
    assert not list(tmp_path.glob("*.tmp"))
    s2, _ = Settings.load(p)
    assert s2.to_dict() == s.to_dict()


def test_clone_is_deep() -> None:
    s, _ = Settings.from_dict({"module_overrides": {"m": {"save_dir": "/x"}}})
    c = s.clone()
    c.module_overrides["m"]["save_dir"] = "/y"
    c.retention.keep = 3
    assert s.override_save_dir("m") == "/x" and s.retention.keep == 10

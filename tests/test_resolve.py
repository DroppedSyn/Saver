from pathlib import Path

from saver.core.resolve import missing_required, resolve_files
from saver.module_api import FileSpec, GameModule


def _mod(include, exclude=()):
    class M(GameModule):
        id = "m"
        display_name = "M"
        version = "1"

        def locate(self, ctx):
            return []

    M.include = tuple(include)
    M.exclude = tuple(exclude)
    return M()


def _touch(root: Path, *rels: str) -> None:
    for r in rels:
        p = root / r
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(r)


def test_first_match_wins(tmp_path: Path) -> None:
    _touch(tmp_path, "save.dat", "options.ini", "new.bin")
    m = _mod(
        [
            FileSpec("save.dat", required=True),
            FileSpec("*.ini", role="settings"),
            FileSpec("*", role="other"),
        ]
    )
    files, w = resolve_files(m, tmp_path)
    assert w == []
    assert [(f.rel, f.spec.role) for f in files] == [
        ("new.bin", "other"),
        ("options.ini", "settings"),
        ("save.dat", "save"),
    ]
    assert files[0].abs == tmp_path / "new.bin"


def test_exclude_beats_include(tmp_path: Path) -> None:
    _touch(tmp_path, "save.dat", "steam_autocloud.vdf", "x.tmp")
    m = _mod([FileSpec("*")], exclude=["steam_autocloud.vdf", "*.tmp"])
    assert [f.rel for f in resolve_files(m, tmp_path)[0]] == ["save.dat"]


def test_unclaimed_ignored_and_required_missing(tmp_path: Path) -> None:
    _touch(tmp_path, "other.txt")
    m = _mod([FileSpec("save.dat", required=True), FileSpec("opt.ini")])
    files, _ = resolve_files(m, tmp_path)
    assert files == []
    assert missing_required(m, files) == ["save.dat"]


def test_symlink_skipped(tmp_path: Path) -> None:
    _touch(tmp_path, "save.dat")
    (tmp_path / "link.dat").symlink_to(tmp_path / "save.dat")
    files, w = resolve_files(_mod([FileSpec("*")]), tmp_path)
    assert [f.rel for f in files] == ["save.dat"]
    assert w == ["skipped symlink link.dat"]


def test_recursion_only_when_requested(tmp_path: Path) -> None:
    _touch(tmp_path, "a.txt", "sub/b.txt", "sub/deep/c.txt", ".saver-staging-ab12/d.txt")
    flat, _ = resolve_files(_mod([FileSpec("*")]), tmp_path)
    assert [f.rel for f in flat] == ["a.txt"]
    rec, _ = resolve_files(_mod([FileSpec("**/*.txt")]), tmp_path)
    assert [f.rel for f in rec] == ["a.txt", "sub/b.txt", "sub/deep/c.txt"]
    # In recursive mode a plain "*" still only claims top-level files.
    mixed, _ = resolve_files(_mod([FileSpec("sub/**/*.txt", role="deep"), FileSpec("*")]), tmp_path)
    assert [(f.rel, f.spec.role) for f in mixed] == [
        ("a.txt", "save"),
        ("sub/b.txt", "deep"),
        ("sub/deep/c.txt", "deep"),
    ]


def test_missing_dir(tmp_path: Path) -> None:
    assert resolve_files(_mod([FileSpec("*")]), tmp_path / "nope") == (
        [],
        ["save folder does not exist"],
    )

import pytest

from saver.platform.vdf import parse_vdf

REAL_SHAPE = r"""
"libraryfolders"
{
	"0"
	{
		"path"		"/home/al/.local/share/Steam"
		"label"		""
		"contentid"		"1234"
		"totalsize"		"0"
		"update_clean_bytes_tally"		"0"
		"time_last_update_verified"		"0"
		"apps"
		{
			"228980"		"1234"
		}
	}
	"1"
	{
		"path"		"/run/media/al/5367c199/SteamLibrary"
		"apps"
		{
		}
	}
	"2"
	{
		"path"		"/mnt/peripheralSSD/SteamLibrary"
		"apps"
		{
			"516750"		"1500000000"
		}
	}
}
"""


def test_real_shape() -> None:
    d = parse_vdf(REAL_SHAPE)
    lf = d["libraryfolders"]
    assert [lf[k]["path"] for k in ("0", "1", "2")] == [
        "/home/al/.local/share/Steam",
        "/run/media/al/5367c199/SteamLibrary",
        "/mnt/peripheralSSD/SteamLibrary",
    ]
    assert lf["2"]["apps"] == {"516750": "1500000000"}
    assert lf["1"]["apps"] == {}


def test_escapes_comments_bare_and_conditionals() -> None:
    text = r"""
    // leading comment
    "root" {
        "q"  "a \"quoted\" \\ value\twith tab"   // trailing
        bare  token
        "cond" "win" [$WIN32]
        "cond" "linux" [$LINUX]
        "nested" { "x" "1" }
        "dup" "first"
        "dup" "second"
    }
    """
    d = parse_vdf(text)["root"]
    assert d["q"] == 'a "quoted" \\ value\twith tab'
    assert d["bare"] == "token"
    assert d["cond"] == "linux"
    assert d["nested"] == {"x": "1"}
    assert d["dup"] == "second"


@pytest.mark.parametrize(
    ("text", "line"),
    [('"a" {\n "b" "c"\n', 2), ('"a" "b"\n}', 2), ('"a"\n"b" "unterminated\n', 2), ('"a"', 1)],
)
def test_malformed_raises_with_line(text: str, line: int) -> None:
    with pytest.raises(ValueError, match=f"line {line}"):
        parse_vdf(text)


def test_empty() -> None:
    assert parse_vdf("") == {}
    assert parse_vdf("// only a comment\n") == {}

import struct

import pytest

from saver import es2
from tests.builders.es2_builder import ES2Writer, _7bit


def test_builder_roundtrip() -> None:
    w = (
        ES2Writer()
        .bool("B", True)
        .int("I", -7)
        .float("F", 2736.99)
        .string("S", "Peräjärvi")
        .string_list("L", ["string(+ 31.10.1995)", "int(0)"])
        .blob("T", es2.HASH_TRANSFORM, 40)
    )
    entries = list(es2.iter_entries(w.to_bytes()))
    assert [e.key for e in entries] == ["B", "I", "F", "S", "L", "T"]
    assert all(e.payload[-1] == es2.END_MARK for e in entries)


def test_real_hex_vectors() -> None:
    # PlayerMoney: ff 6b d7 3e 6e <f32> 7b ; PlayerPermaDeath: ff 9c 7c 4d ad 00 7b
    money = bytes.fromhex("ff6bd73e6e") + struct.pack("<f", 2736.99) + b"\x7b"
    perma = bytes.fromhex("ff9c7c4dad007b")
    assert es2.parse_scalar(money) == pytest.approx(2736.99, abs=1e-3)
    assert es2.parse_scalar(perma) is False
    # graveyard Deathdates: 53 ff ee f1 e9 fd 00 01 00 00 00 14 "string(+ 31.10.1995)" 7b
    s = b"string(+ 31.10.1995)"
    assert len(s) == 0x14
    dd = bytes.fromhex("53ffeef1e9fd0001000000") + b"\x14" + s + b"\x7b"
    assert es2.read_list_count(dd) == 1


def test_scalars_of_every_type() -> None:
    data = (
        ES2Writer()
        .bool("b", True)
        .int("i", 42)
        .float("f", 1.5)
        .string("s", "x" * 200)  # multi-byte 7-bit length
        .blob("v", es2.HASH_VECTOR3, 12)
        .blob("c", es2.HASH_COLOR, 16)
        .blob("m", es2.HASH_MESH, 300)
        .string_list("l", ["a"])
        .to_bytes()
    )
    assert es2.read_scalars(data) == {"b": True, "i": 42, "f": 1.5, "s": "x" * 200}


def test_list_count() -> None:
    w = ES2Writer().string_list("L", ["a", "b", "c"]).string_list("E", [])
    entries = {e.key: e for e in es2.iter_entries(w.to_bytes())}
    assert es2.read_list_count(entries["L"].payload) == 3
    assert es2.read_list_count(entries["E"].payload) == 0
    assert es2.read_list_count(b"\xff\x00") is None
    assert es2.find_entry(w.to_bytes(), "L").key == "L"
    assert es2.find_entry(w.to_bytes(), "nope") is None


def test_7bit() -> None:
    for n in (0, 1, 127, 128, 300, 2**21 + 5):
        assert es2.read_7bit_int(_7bit(n), 0) == (n, len(_7bit(n)))
    assert es2.read_7bit_int(b"\x80\x80", 0) is None


def test_desync_stops_cleanly() -> None:
    good = ES2Writer().int("a", 1).int("b", 2).to_bytes()
    assert es2.read_scalars(good + b"\x00garbage") == {"a": 1, "b": 2}


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x7e",
        b"\x7e\x05ab",
        b"\x7e\x01a\xff\xff\xff\xff",  # negative payload length
        b"\x7e\x01a\x00\x00\x00\x7f",  # payload longer than data
        bytes(range(256)) * 4,
        ES2Writer().string("s", "hello").to_bytes()[:-3],  # truncated
        b"\x7e\x01a\x06\x00\x00\x00\xff\xee\xf1\xe9\xfd\x85",  # string with bad 7-bit length
    ],
)
def test_garbage_never_raises(data: bytes) -> None:
    es2.read_scalars(data)
    list(es2.iter_entries(data))
    es2.read_list_count(data)
    es2.parse_scalar(data)


def test_set_bool_flips_in_place() -> None:
    data = ES2Writer().int("A", 5).bool("WindshieldBroken", True).string("S", "x").to_bytes()
    out = es2.set_bool(data, "WindshieldBroken", False)
    assert len(out) == len(data)
    assert es2.read_scalars(out) == {"A": 5, "WindshieldBroken": False, "S": "x"}
    assert sum(a != b for a, b in zip(data, out, strict=True)) == 1
    assert es2.set_bool(out, "WindshieldBroken", True) == data


def test_set_bool_sets_every_duplicate() -> None:
    data = ES2Writer().bool("K", True).int("X", 1).bool("K", True).to_bytes()
    out = es2.set_bool(data, "K", False)
    assert [e.payload[5] for e in es2.iter_entries(out) if e.key == "K"] == [0, 0]


@pytest.mark.parametrize(
    ("writer", "message"),
    [
        (ES2Writer().int("Other", 1), "not in this save"),
        (ES2Writer().int("K", 1), "not a true/false value"),
        (ES2Writer().bool("K", True).string("K", "yes"), "not a true/false value"),
    ],
)
def test_set_bool_refuses(writer, message) -> None:
    with pytest.raises(es2.ES2EditError, match=message):
        es2.set_bool(writer.to_bytes(), "K", False)


def test_set_float_in_place_and_every_duplicate() -> None:
    data = ES2Writer().float("K", 16.7).int("Other", 5).float("K", -770.25).to_bytes()
    out = es2.set_float(data, "K", 127.0)
    assert len(out) == len(data)
    assert [es2.parse_scalar(e.payload) for e in es2.iter_entries(out)] == [127.0, 5, 127.0]


@pytest.mark.parametrize(
    ("writer", "message"),
    [
        (ES2Writer().float("Other", 1.0), "not in this save"),
        (ES2Writer().int("K", 1), "not a decimal number"),
        (ES2Writer().float("K", 1.0).bool("K", True), "not a decimal number"),
    ],
)
def test_set_float_refuses(writer, message) -> None:
    with pytest.raises(es2.ES2EditError, match=message):
        es2.set_float(writer.to_bytes(), "K", 2.0)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_set_float_refuses_non_finite(value) -> None:
    with pytest.raises(es2.ES2EditError, match="finite"):
        es2.set_float(ES2Writer().float("K", 1.0).to_bytes(), "K", value)

from decimal import Decimal
from pathlib import Path

import pytest

from app.cobol.copybook import CopybookError, RecordError, load_copybook, parse_copybook

CPY = Path(__file__).resolve().parents[1] / "cobol" / "copybooks"


@pytest.mark.parametrize(
    "file,prefix,size",
    [
        ("RESPHDR.cpy", "RESP-", 72),
        ("CUSTREC.cpy", "CUST-", 101),
        ("REQ-CUSTINQ.cpy", "REQ-", 6),
        ("REQ-CUSTLIST.cpy", "REQ-", 10),
        ("REQ-CUSTADD.cpy", "REQ-", 86),
        ("REQ-LOANCALC.cpy", "REQ-", 22),
        ("RES-LOANCALC.cpy", "RES-", 49),
    ],
)
def test_project_copybooks_have_expected_size(file, prefix, size):
    assert load_copybook(CPY / file, prefix=prefix).size == size


def test_seed_file_matches_layout():
    layout = load_copybook(CPY / "CUSTREC.cpy", prefix="CUST-")
    lines = (CPY.parent / "data" / "customers.dat").read_bytes().split(b"\n")
    records = [layout.decode(line) for line in lines if line]
    assert len(records) == 12
    assert all(len(line) == layout.size for line in lines if line)
    assert records[0]["name"] == "Ana Beatriz Souza"
    assert records[0]["balance"] == Decimal("15230.50")


def test_roundtrip_customer_record():
    layout = load_copybook(CPY / "CUSTREC.cpy", prefix="CUST-")
    values = {
        "id": 7,
        "name": "José da Silva",
        "document": "12345678901",
        "email": "jose@example.com",
        "balance": Decimal("-1234.56"),
        "status": "B",
        "since": 20240131,
    }
    raw = layout.encode(values)
    assert len(raw) == 101
    assert raw.endswith(b"-00000123456B20240131")
    assert layout.decode(raw) == values


def test_decode_pads_short_records_with_spaces():
    layout = parse_copybook("01 R.\n 05 A PIC X(5).\n 05 B PIC 9(3).")
    assert layout.decode(b"AB") == {"a": "AB", "b": 0}


def test_scaled_and_signed_numbers():
    layout = parse_copybook("01 R.\n 05 V PIC S9(3)V99 SIGN IS TRAILING SEPARATE.")
    assert layout.decode(b"12345-")["v"] == Decimal("-123.45")
    assert layout.encode({"v": Decimal("0.5")}) == b"00050+"


def test_overpunch_sign_like_gnucobol():
    layout = parse_copybook("01 R.\n 05 V PIC S9(3).")
    assert layout.encode({"v": -123}) == b"12s"
    assert layout.decode(b"12s")["v"] == -123
    assert layout.decode(b"123")["v"] == 123


def test_nested_groups_and_filler_and_prefix():
    text = """
    *> comentário
    01 REG.
       05 REG-ID        PIC 9(4).
       05 FILLER        PIC X(2).
       05 REG-ENDERECO.
          10 REG-RUA    PIC X(8).
          10 REG-NUM    PIC 9(3).
    """
    layout = parse_copybook(text, prefix="REG-")
    assert layout.size == 17
    raw = layout.encode({"id": 1, "endereco": {"rua": "Brasil", "num": 42}})
    assert raw == b"0001  Brasil  042"
    assert layout.decode(raw) == {"id": 1, "endereco": {"rua": "Brasil", "num": 42}}


def test_shorthand_pic_without_parentheses():
    layout = parse_copybook("01 R.\n 05 A PIC XXX.\n 05 B PIC 99V9.")
    assert layout.size == 6
    assert layout.decode(b"ABC123")["b"] == Decimal("12.3")


def test_encode_rejects_overflow_and_decimals_and_negatives():
    layout = parse_copybook("01 R.\n 05 N PIC X(3).\n 05 V PIC 9(2)V9.")
    with pytest.raises(RecordError):
        layout.encode({"n": "ABCD", "v": 1})
    with pytest.raises(RecordError):
        layout.encode({"n": "A", "v": 100})
    with pytest.raises(RecordError):
        layout.encode({"n": "A", "v": Decimal("1.25")})
    with pytest.raises(RecordError):
        layout.encode({"n": "A", "v": -1})


def test_encode_blocks_control_characters_record_injection():
    layout = parse_copybook("01 R.\n 05 N PIC X(20).")
    for bad in ("linha1\nlinha2", "a\rb", "nul\x00", "tab\t"):
        with pytest.raises(RecordError):
            layout.encode({"n": bad})


def test_encode_unknown_and_missing_fields():
    layout = parse_copybook("01 R.\n 05 A PIC X.\n 05 B PIC X.")
    with pytest.raises(RecordError, match="desconhecidos"):
        layout.encode({"a": "x", "b": "y", "c": "z"})
    with pytest.raises(RecordError, match="ausentes"):
        layout.encode({"a": "x"})


def test_decode_errors():
    layout = parse_copybook("01 R.\n 05 N PIC 9(3).")
    with pytest.raises(RecordError):
        layout.decode(b"1A3")
    with pytest.raises(RecordError, match="excede"):
        layout.decode(b"12345")


@pytest.mark.parametrize(
    "text",
    [
        "01 R.\n 05 A PIC S9(5) COMP-3.",
        "01 R.\n 05 A PIC X OCCURS 5 TIMES.",
        "01 R.\n 05 A PIC X.\n 05 B REDEFINES A PIC 9.",
        "01 R.\n 05 A PIC Z(5)9.",
        "05 A PIC X.",
        "01 R.\n 05 A.",
        "01 R.\n 05 A PIC S9(3) SIGN LEADING.",
    ],
)
def test_unsupported_or_invalid_copybooks_fail_clearly(text):
    with pytest.raises(CopybookError):
        parse_copybook(text)


def test_duplicate_json_keys_are_rejected():
    with pytest.raises(CopybookError, match="duplicada"):
        parse_copybook("01 R.\n 05 A-X PIC X.\n 05 A_X PIC X.")

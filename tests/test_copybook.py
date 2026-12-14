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
        ("REQ-CUSTDOC.cpy", "REQ-", 14),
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
        "01 R.\n 05 A PIC S9(5) COMP.",
        "01 R.\n 05 A PIC S9(5) BINARY.",
        "01 R.\n 05 A PIC X OCCURS 5 TIMES.",
        '01 R.\n 05 A PIC X VALUE "x" OCCURS 5 TIMES.',
        "01 R.\n 05 A PIC X.\n 05 B REDEFINES A PIC 9.",
        "01 R.\n 05 A PIC Z(5)9.",
        "05 A PIC X.",
        "01 R.\n 05 A.",
        "01 R.\n 05 A PIC 9(3) SIGN LEADING SEPARATE.",
        "01 R.\n 05 A PIC 9V9V9.",
        "01 R.\n 05 A PIC 9V.",
        "01 R.\n 05 G.\n   60 A PIC X.",
        "01 R.\n 05 A PIC X(3) COMP-3.",
        "01 R.\n 05 A PIC S9(3) COMP-3 SIGN LEADING SEPARATE.",
    ],
)
def test_unsupported_or_invalid_copybooks_fail_clearly(text):
    with pytest.raises(CopybookError):
        parse_copybook(text)


def test_duplicate_json_keys_are_rejected():
    with pytest.raises(CopybookError, match="duplicada"):
        parse_copybook("01 R.\n 05 A-X PIC X.\n 05 A_X PIC X.")


def test_comp3_packed_decimal_matches_gnucobol_bytes():
    # Bytes conferidos contra um programa GnuCOBOL 3.1.2 real.
    layout = parse_copybook(
        "01 REG.\n"
        " 05 C PIC S9(5)V99 COMP-3.\n"
        " 05 D PIC 9(4) PACKED-DECIMAL.\n"
        " 05 G PIC S9(4)V99 COMPUTATIONAL-3."
    )
    raw = bytes.fromhex("1234567d" "00042f" "0000000c")
    assert layout.size == 11 and layout.binary
    assert layout.decode(raw) == {"c": Decimal("-12345.67"), "d": 42, "g": Decimal("0.00")}
    assert layout.encode({"c": Decimal("-12345.67"), "d": 42, "g": 0}) == raw
    assert layout.describe()[0]["usage"] == "comp-3"


def test_comp3_rejects_invalid_nibbles():
    layout = parse_copybook("01 R.\n 05 A PIC S9(3) COMP-3.")
    with pytest.raises(RecordError):
        layout.decode(bytes.fromhex("12ab"))  # dígito A inválido
    with pytest.raises(RecordError):
        layout.decode(bytes.fromhex("1239"))  # sinal 9 inválido
    unsigned = parse_copybook("01 R.\n 05 A PIC 9(3) COMP-3.")
    with pytest.raises(RecordError):
        unsigned.decode(bytes.fromhex("123d"))  # negativo em PIC sem sinal
    too_big = parse_copybook("01 R.\n 05 A PIC S9(4) COMP-3.")
    with pytest.raises(RecordError):
        too_big.decode(bytes.fromhex("12345c"))  # 12345 não cabe em 9(4)


def test_sign_clause_inherited_from_group():
    layout = parse_copybook(
        "01 REG.\n"
        " 05 GRP SIGN LEADING SEPARATE.\n"
        "   10 A PIC S9(3).\n"
        "   10 NOME PIC X(4).\n"
        "   10 B PIC 9(2).\n"
    )
    # Só o numérico com sinal herda; texto e sem-sinal ficam como estão.
    assert layout.size == 4 + 4 + 2
    assert layout.decode(b"-123ANA 42") == {"grp": {"a": -123, "nome": "ANA", "b": 42}}
    assert layout.encode({"grp": {"a": 5, "nome": "ANA", "b": 42}}) == b"+005ANA 42"


def test_sign_leading_overpunch_matches_gnucobol():
    layout = parse_copybook("01 R.\n 05 A PIC S9(3) SIGN LEADING.")
    assert layout.encode({"a": -123}) == b"q23"
    assert layout.decode(b"q23")["a"] == -123
    assert layout.encode({"a": 123}) == b"123"


def test_value_clause_anywhere_and_literals_with_punctuation():
    layout = parse_copybook(
        '01 R.\n 05 A VALUE "OLA. MUNDO *> x" PIC X(5).\n'
        " 05 B PIC 9(2) VALUE 42.\n"
        " 05 C PIC X VALUE ALL 'Z'."
    )
    assert layout.size == 8
    assert layout.decode(b"ABCDE42Z") == {"a": "ABCDE", "b": 42, "c": "Z"}


def test_elementary_01_record_and_filler_group():
    layout = parse_copybook("01 CODIGO PIC 9(4).")
    assert layout.decode(b"0042") == {"codigo": 42}
    assert layout.encode({"codigo": 7}) == b"0007"
    layout = parse_copybook("01 R.\n 05 FILLER.\n   10 A PIC X(2).\n 05 B PIC 9.")
    assert layout.decode(b"XY7") == {"b": 7}
    assert layout.encode({"b": 7}) == b"  7"


def test_hostile_copybooks_fail_with_copybook_error():
    with pytest.raises(CopybookError):
        parse_copybook("01 R.\n 05 A PIC 9(" + "9" * 5000 + ").")
    with pytest.raises(CopybookError):
        parse_copybook("01 R.\n 05 A PIC X(2000000).")
    layout = parse_copybook("01 R.\n 05 A PIC 9(3).")
    with pytest.raises(RecordError):
        layout.encode({"a": "1E+100000000"})
    with pytest.raises(RecordError):
        layout.encode({"a": "1_000"})
    with pytest.raises(RecordError):
        layout.encode({"a": "nan"})


def test_group_leaf_key_collision_rejected_both_orders():
    with pytest.raises(CopybookError, match="duplicada"):
        parse_copybook("01 R.\n 05 G.\n   10 X PIC X.\n 05 G PIC X.")
    with pytest.raises(CopybookError, match="duplicada"):
        parse_copybook("01 R.\n 05 G PIC X.\n 05 G.\n   10 X PIC X.")

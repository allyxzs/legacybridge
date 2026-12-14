"""Implementação de REFERÊNCIA (em Python) do contrato das rotinas COBOL.

Serve para dois propósitos:

1. Rodar a suíte de testes da API sem exigir GnuCOBOL instalado
   (``tests/conftest.py`` gera executáveis "falsos" que chamam este módulo).
2. Documentar, em código executável, o comportamento esperado de cada rotina.

Com GnuCOBOL disponível (``make cobol``), a mesma suíte roda contra os
binários reais - veja ``LB_TEST_REAL_COBOL`` em ``tests/conftest.py``.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.cobol.copybook import load_copybook  # noqa: E402

CPY = ROOT / "cobol" / "copybooks"
HEADER = load_copybook(CPY / "RESPHDR.cpy", prefix="RESP-")
CUSTOMER = load_copybook(CPY / "CUSTREC.cpy", prefix="CUST-")


def _header(status: str, message: str, count: int = 0, total: int = 0) -> bytes:
    return HEADER.encode({"status": status, "message": message, "count": count, "total": total})


def _customer_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in path.read_bytes().split(b"\n"):
        if line.strip():
            try:
                records.append(CUSTOMER.decode(line))
            except ValueError:
                continue
    return records


def _is_digits(text: str) -> bool:
    return text.isdigit()


def custinq(line: bytes, data_file: Path) -> list[bytes]:
    req = load_copybook(CPY / "REQ-CUSTINQ.cpy", prefix="REQ-").decode(line)
    if req["cust_id"] <= 0:
        return [_header("08", "INVALID CUSTOMER ID")]
    for rec in _customer_lines(data_file):
        if rec["id"] == req["cust_id"]:
            return [_header("00", "OK", 1, 1), CUSTOMER.encode(rec)]
    return [_header("04", "CUSTOMER NOT FOUND")]


def custlist(line: bytes, data_file: Path) -> list[bytes]:
    req = load_copybook(CPY / "REQ-CUSTLIST.cpy", prefix="REQ-").decode(line)
    if req["limit"] > 100:
        return [_header("08", "LIMIT CANNOT EXCEED 100")]
    if req["status"] not in ("", "A", "I", "B"):
        return [_header("08", "STATUS FILTER MUST BE A, I, B OR BLANK")]
    limit = req["limit"] or 20
    matches = [r for r in _customer_lines(data_file) if not req["status"] or r["status"] == req["status"]]
    page = matches[req["offset"] : req["offset"] + limit]
    return [_header("00", "OK", len(page), len(matches))] + [CUSTOMER.encode(r) for r in page]


def custadd(line: bytes, data_file: Path) -> list[bytes]:
    req = load_copybook(CPY / "REQ-CUSTADD.cpy", prefix="REQ-").decode(line)
    if not req["name"].strip():
        return [_header("08", "NAME IS REQUIRED")]
    if req["balance"] < 0:
        return [_header("08", "INITIAL BALANCE CANNOT BE NEGATIVE")]
    if req["email"] and "@" not in req["email"]:
        return [_header("08", "EMAIL MUST CONTAIN @")]
    existing = _customer_lines(data_file)
    if req["document"] and any(r["document"] == req["document"] for r in existing):
        return [_header("12", "DOCUMENT ALREADY REGISTERED")]
    today = date.today()
    record = {
        "id": max((r["id"] for r in existing), default=0) + 1,
        "name": req["name"],
        "document": req["document"],
        "email": req["email"],
        "balance": req["balance"],
        "status": "A",
        "since": today.year * 10000 + today.month * 100 + today.day,
    }
    encoded = CUSTOMER.encode(record)
    data_file.parent.mkdir(parents=True, exist_ok=True)
    needs_newline = (
        data_file.exists() and data_file.stat().st_size > 0
        and not data_file.read_bytes().endswith(b"\n")
    )
    with open(data_file, "ab") as fh:
        if needs_newline:
            fh.write(b"\n")
        fh.write(encoded.rstrip(b" ") + b"\n")
    return [_header("00", "CUSTOMER CREATED", 1, 1), encoded]


def _q(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def price_installment(principal: Decimal, annual_rate: Decimal, months: int) -> dict[str, Decimal] | None:
    """Mesma aritmética de LOANCALC (arredondamento ROUNDED = meio para cima)."""
    monthly = _q(annual_rate / Decimal(1200), 12)
    if monthly == 0:
        installment = _q(principal / months, 2)
    else:
        factor = Decimal(1)
        for _ in range(months):
            factor = _q(factor * (1 + monthly), 12)
            if factor >= Decimal(10) ** 15:
                return None
        installment = _q(principal * monthly * factor / (factor - 1), 2)
    total = installment * months
    return {
        "installment": installment,
        "total_paid": total,
        "total_interest": total - principal,
        "monthly_rate": _q(monthly, 8),
    }


def loancalc(line: bytes, data_file: Path) -> list[bytes]:
    req = load_copybook(CPY / "REQ-LOANCALC.cpy", prefix="REQ-").decode(line)
    if req["principal"] <= 0:
        return [_header("08", "PRINCIPAL MUST BE GREATER THAN ZERO")]
    if not 1 <= req["months"] <= 360:
        return [_header("08", "MONTHS MUST BE BETWEEN 1 AND 360")]
    result = price_installment(req["principal"], req["annual_rate"], req["months"])
    if result is None:
        return [_header("08", "CALCULATION OVERFLOW - REVIEW RATE AND TERM")]
    detail = load_copybook(CPY / "RES-LOANCALC.cpy", prefix="RES-").encode(result)
    return [_header("00", "OK", 1, 1), detail]


def custdoc(line: bytes, data_file: Path) -> list[bytes]:
    req = load_copybook(CPY / "REQ-CUSTDOC.cpy", prefix="REQ-").decode(line)
    document = req["document"]
    if len(document) not in (11, 14) or not document.isdigit():
        return [_header("08", "DOCUMENT MUST BE 11 OR 14 DIGITS")]
    for rec in _customer_lines(data_file):
        if rec["document"] == document:
            return [_header("00", "OK", 1, 1), CUSTOMER.encode(rec)]
    return [_header("04", "CUSTOMER NOT FOUND")]


PROGRAMS = {
    "custinq": custinq,
    "custlist": custlist,
    "custadd": custadd,
    "custdoc": custdoc,
    "loancalc": loancalc,
}


def main(program: str) -> None:
    """Ponto de entrada dos executáveis falsos: stdin -> stdout, como o COBOL."""
    data_file = Path(os.environ.get("LB_CUSTOMER_FILE") or "data/customers.dat")
    line = sys.stdin.buffer.readline().rstrip(b"\n")
    out = PROGRAMS[program](line, data_file)
    sys.stdout.buffer.write(b"\n".join(out) + b"\n")
    sys.stdout.buffer.flush()

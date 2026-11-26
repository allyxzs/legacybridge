#!/usr/bin/env python3
"""Gera cobol/data/customers.dat (dados 100% fictícios) usando o próprio codec."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.cobol.copybook import load_copybook  # noqa: E402

CUSTOMERS = [
    (1, "Ana Beatriz Souza", "11144477735", "ana.souza@example.com", "15230.50", "A", 20190312),
    (2, "Carlos Eduardo Lima", "52998224725", "carlos.lima@example.com", "820.00", "A", 20200721),
    (3, "Mariana Ferreira", "39053344705", "mariana.f@example.com", "-125.90", "A", 20210105),
    (4, "Tech Soluções Ltda", "11222333000181", "contato@techsolucoes.example", "98400.00", "A", 20180530),
    (5, "João Pedro Alves", "86288366757", "joao.alves@example.com", "0.00", "I", 20220219),
    (6, "Fernanda Costa", "71428793860", "fernanda.costa@example.com", "4310.75", "A", 20220908),
    (7, "Padaria Pão Quente ME", "45723174000110", "padaria@paoquente.example", "-2300.00", "B", 20170114),
    (8, "Ricardo Nogueira", "09870987609", "ricardo.n@example.com", "57.30", "A", 20230427),
    (9, "Patrícia Moura", "02945856100", "patricia.moura@example.com", "12000.00", "A", 20230611),
    (10, "Lucas Henrique Dias", "15350946056", "lucas.dias@example.com", "310.00", "I", 20231130),
    (11, "Beatriz Cavalcanti", "63258147909", "bia.cavalcanti@example.com", "7788.10", "A", 20240215),
    (12, "Oficina Mecânica Rápida", "33000167000101", "oficina@rapida.example", "1500.00", "A", 20240718),
]


def main() -> None:
    layout = load_copybook(ROOT / "cobol/copybooks/CUSTREC.cpy", prefix="CUST-")
    lines = [
        layout.encode(
            {"id": i, "name": n, "document": d, "email": e, "balance": Decimal(b), "status": s, "since": since}
        )
        for i, n, d, e, b, s, since in CUSTOMERS
    ]
    target = ROOT / "cobol/data/customers.dat"
    target.write_bytes(b"\n".join(lines) + b"\n")
    print(f"{len(lines)} clientes gravados em {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

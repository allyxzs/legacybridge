"""Catálogo das rotinas COBOL expostas pela API.

Para publicar uma nova rotina: escreva ``cobol/src/<nome>.cob``, os copybooks de
entrada/saída e registre-a aqui (veja docs/COBOL_CONTRACT.md).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProgramSpec:
    name: str  # nome do executável (e do .cob)
    request_copybook: str
    request_prefix: str
    detail_copybook: str | None = None
    detail_prefix: str = ""
    writes: bool = False  # True -> chamadas serializadas com flock


HEADER_COPYBOOK = "RESPHDR.cpy"
HEADER_PREFIX = "RESP-"

PROGRAMS: dict[str, ProgramSpec] = {
    "custinq": ProgramSpec("custinq", "REQ-CUSTINQ.cpy", "REQ-", "CUSTREC.cpy", "CUST-"),
    "custlist": ProgramSpec("custlist", "REQ-CUSTLIST.cpy", "REQ-", "CUSTREC.cpy", "CUST-"),
    "custadd": ProgramSpec("custadd", "REQ-CUSTADD.cpy", "REQ-", "CUSTREC.cpy", "CUST-", writes=True),
    "custdoc": ProgramSpec("custdoc", "REQ-CUSTDOC.cpy", "REQ-", "CUSTREC.cpy", "CUST-"),
    "loancalc": ProgramSpec("loancalc", "REQ-LOANCALC.cpy", "REQ-", "RES-LOANCALC.cpy", "RES-"),
}

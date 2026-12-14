"""Serviço de clientes: traduz API <-> rotinas COBOL (CUSTINQ, CUSTLIST, CUSTADD)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.cobol.runner import CobolRunner
from app.errors import COBOL_STATUS_TO_HTTP, APIError
from app.schemas import (
    STATUS_FROM_COBOL,
    STATUS_TO_COBOL,
    Customer,
    CustomerCreate,
    CustomerPage,
    CustomerStatus,
)

_MESSAGES = {
    "04": "Cliente não encontrado.",
    "08": "A rotina COBOL rejeitou os dados enviados.",
    "12": "Já existe um cliente com este documento.",
}


def first_record(result) -> dict[str, Any]:
    """Primeiro registro de uma resposta ok; ausência é quebra de contrato."""
    if not result.records:
        raise APIError(
            502, "legacy_error", "A rotina legada falhou. Informe o request_id ao suporte."
        )
    return result.records[0]


def raise_for_status(status: str, message: str) -> None:
    """Converte um status de negócio do COBOL em erro HTTP."""
    if status == "00":
        return
    if status in COBOL_STATUS_TO_HTTP:
        http_status, code = COBOL_STATUS_TO_HTTP[status]
        details = {"cobol_status": status, "cobol_message": message.strip()}
        raise APIError(http_status, code, _MESSAGES.get(status, message), details=details)
    raise APIError(502, "legacy_error", "A rotina legada falhou. Informe o request_id ao suporte.")


def _parse_date(value: int) -> date | None:
    text = f"{value:08d}"
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:]))
    except ValueError:
        return None


def to_customer(record: dict[str, Any]) -> Customer:
    return Customer(
        id=record["id"],
        name=record["name"],
        document=record["document"],
        email=record["email"],
        balance=record["balance"],
        status=STATUS_FROM_COBOL.get(record["status"], CustomerStatus.UNKNOWN),
        customer_since=_parse_date(record["since"]),
    )


class CustomerService:
    def __init__(self, runner: CobolRunner) -> None:
        self.runner = runner

    def get(self, customer_id: int) -> Customer:
        if not 1 <= customer_id <= 999_999:
            raise APIError(404, "not_found", _MESSAGES["04"])
        result = self.runner.call("custinq", {"cust_id": customer_id})
        raise_for_status(result.status, result.message)
        return to_customer(first_record(result))

    def get_by_document(self, document: str) -> Customer:
        """Consulta pela chave natural (CPF/CNPJ) via rotina CUSTDOC."""
        result = self.runner.call("custdoc", {"document": document})
        raise_for_status(result.status, result.message)
        return to_customer(first_record(result))

    def list(self, offset: int, limit: int, status: CustomerStatus | None) -> CustomerPage:
        code = STATUS_TO_COBOL[status] if status else ""
        result = self.runner.call("custlist", {"offset": offset, "limit": limit, "status": code})
        raise_for_status(result.status, result.message)
        return CustomerPage(
            items=[to_customer(r) for r in result.records],
            total=result.total,
            offset=offset,
            limit=limit,
        )

    def create(self, data: CustomerCreate) -> Customer:
        result = self.runner.call(
            "custadd",
            {
                "name": data.name,
                "document": data.document,
                "email": data.email,
                "balance": Decimal(data.balance),
            },
        )
        raise_for_status(result.status, result.message)
        return to_customer(first_record(result))

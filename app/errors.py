"""Exceções de domínio e mapeamento COBOL -> HTTP."""

from __future__ import annotations

from typing import Any


class APIError(Exception):
    """Erro de negócio/HTTP com corpo padronizado."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


# Códigos de retorno do cabeçalho COBOL (RESPHDR.cpy) -> (HTTP, código de erro)
COBOL_STATUS_TO_HTTP: dict[str, tuple[int, str]] = {
    "04": (404, "not_found"),
    "08": (422, "validation_error"),
    "12": (409, "conflict"),
}

"""Dependências e respostas de erro compartilhadas pelos roteadores."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.schemas import ErrorResponse
from app.services.customers import CustomerService
from app.services.loans import LoanService

AUTH_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Credenciais ausentes, inválidas ou token expirado."},
    403: {"model": ErrorResponse, "description": "O cliente não possui o escopo necessário."},
}

LEGACY_ERRORS: dict[int | str, dict[str, Any]] = {
    502: {"model": ErrorResponse, "description": "A rotina COBOL falhou ou respondeu fora do contrato."},
    503: {"model": ErrorResponse, "description": "Rotina COBOL indisponível ou fila cheia (veja Retry-After)."},
    504: {"model": ErrorResponse, "description": "A rotina COBOL excedeu o tempo limite."},
}

VALIDATION_ERROR: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "Dados inválidos (validação da API ou regra de negócio do COBOL)."},
}


def get_customer_service(request: Request) -> CustomerService:
    return request.app.state.customers


def get_loan_service(request: Request) -> LoanService:
    return request.app.state.loans

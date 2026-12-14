from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Response, Security

from app.routers.common import AUTH_ERRORS, LEGACY_ERRORS, VALIDATION_ERROR, get_customer_service
from app.schemas import Customer, CustomerCreate, CustomerPage, CustomerStatus, ErrorResponse
from app.security import Principal, authenticate
from app.services.customers import CustomerService

router = APIRouter(prefix="/api/v1/customers", tags=["Clientes (CUSTINQ · CUSTLIST · CUSTADD · CUSTDOC)"])


@router.get(
    "",
    response_model=CustomerPage,
    summary="Listar clientes",
    responses={**AUTH_ERRORS, **LEGACY_ERRORS, **VALIDATION_ERROR},
)
def list_customers(
    offset: int = Query(0, ge=0, le=999_999, description="Quantos registros pular."),
    limit: int = Query(20, ge=1, le=100, description="Tamanho da página (máx. 100)."),
    status: Literal["ACTIVE", "INACTIVE", "BLOCKED"] | None = Query(None, description="Filtra por situação."),
    _: Principal = Security(authenticate, scopes=["customers:read"]),
    service: CustomerService = Depends(get_customer_service),
) -> CustomerPage:
    """Executa a rotina **CUSTLIST** e converte cada registro de 101 bytes em JSON."""
    return service.list(offset, limit, CustomerStatus(status) if status else None)


@router.get(
    "/by-document/{document}",
    response_model=Customer,
    summary="Consultar cliente por documento (CPF/CNPJ)",
    responses={
        **AUTH_ERRORS,
        **LEGACY_ERRORS,
        404: {"model": ErrorResponse, "description": "Cliente não encontrado (status COBOL 04)."},
    },
)
def get_customer_by_document(
    document: str = Path(
        ..., pattern=r"^(\d{11}|\d{14})$", description="CPF (11 dígitos) ou CNPJ (14 dígitos)."
    ),
    _: Principal = Security(authenticate, scopes=["customers:read"]),
    service: CustomerService = Depends(get_customer_service),
) -> Customer:
    """Executa a rotina **CUSTDOC**: consulta pela chave natural que os
    sistemas chamadores conhecem, sem precisar do ID interno."""
    return service.get_by_document(document)


@router.get(
    "/{customer_id}",
    response_model=Customer,
    summary="Consultar cliente por ID",
    responses={
        **AUTH_ERRORS,
        **LEGACY_ERRORS,
        404: {"model": ErrorResponse, "description": "Cliente não encontrado (status COBOL 04)."},
    },
)
def get_customer(
    customer_id: int = Path(..., ge=1, le=999_999, description="CUST-ID (PIC 9(6))."),
    _: Principal = Security(authenticate, scopes=["customers:read"]),
    service: CustomerService = Depends(get_customer_service),
) -> Customer:
    """Executa a rotina **CUSTINQ**."""
    return service.get(customer_id)


@router.post(
    "",
    response_model=Customer,
    status_code=201,
    summary="Cadastrar cliente",
    responses={
        **AUTH_ERRORS,
        **LEGACY_ERRORS,
        **VALIDATION_ERROR,
        409: {"model": ErrorResponse, "description": "Documento já cadastrado (status COBOL 12)."},
    },
)
def create_customer(
    payload: CustomerCreate,
    response: Response,
    _: Principal = Security(authenticate, scopes=["customers:write"]),
    service: CustomerService = Depends(get_customer_service),
) -> Customer:
    """Executa a rotina **CUSTADD**. As regras (documento duplicado, saldo negativo…) são do COBOL.

    As escritas são serializadas com `flock`, então chamadas concorrentes não corrompem o arquivo.
    """
    customer = service.create(payload)
    response.headers["Location"] = f"/api/v1/customers/{customer.id}"
    return customer


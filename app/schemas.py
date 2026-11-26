"""Modelos Pydantic (contratos da API REST - aparecem no Swagger)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# Valores monetários entram como número ou string e saem como número JSON.
Money = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]


class CustomerStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


# Código de 1 byte do registro COBOL <-> valor da API
STATUS_FROM_COBOL = {"A": CustomerStatus.ACTIVE, "I": CustomerStatus.INACTIVE, "B": CustomerStatus.BLOCKED}
STATUS_TO_COBOL = {v: k for k, v in STATUS_FROM_COBOL.items()}


# --------------------------------------------------------------------------- #
# Erros e autenticação
# --------------------------------------------------------------------------- #
class ErrorBody(BaseModel):
    code: str = Field(examples=["not_found"], description="Código estável para tratamento programático.")
    message: str = Field(examples=["Cliente não encontrado."])
    request_id: str = Field(examples=["5f0c9d3a7b1e4c2a8d6e0f1a2b3c4d5e"], description="Use ao abrir chamados.")
    details: Any | None = Field(default=None, description="Detalhes de validação, quando houver.")


class ErrorResponse(BaseModel):
    error: ErrorBody


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Validade do token em segundos.", examples=[3600])
    scope: str = Field(description="Escopos concedidos, separados por espaço.", examples=["customers:read loans:simulate"])


# --------------------------------------------------------------------------- #
# Clientes
# --------------------------------------------------------------------------- #
class Customer(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": 1,
                "name": "Ana Beatriz Souza",
                "document": "11144477735",
                "email": "ana.souza@example.com",
                "balance": 15230.5,
                "status": "ACTIVE",
                "customer_since": "2019-03-12",
            }
        }
    )

    id: int = Field(description="Chave do cliente (CUST-ID, PIC 9(6)).")
    name: str = Field(description="CUST-NAME, PIC X(30).")
    document: str = Field(description="CPF (11 dígitos) ou CNPJ (14 dígitos).")
    email: str
    balance: Money = Field(description="CUST-BALANCE, PIC S9(9)V99. Negativo = devedor.")
    status: CustomerStatus
    customer_since: date | None = Field(default=None, description="CUST-SINCE (AAAAMMDD) convertido para ISO-8601.")


class CustomerCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Roberta Menezes",
                "document": "98765432100",
                "email": "roberta@example.com",
                "balance": 250.0,
            }
        }
    )

    name: str = Field(min_length=2, max_length=30, description="Máximo de 30 bytes (PIC X(30)).")
    document: str = Field(pattern=r"^(\d{11}|\d{14})$", description="CPF ou CNPJ, somente dígitos.")
    email: str = Field(max_length=30, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    balance: Money = Field(default=Decimal("0"), ge=0, max_digits=11, decimal_places=2, description="Saldo inicial.")


class CustomerPage(BaseModel):
    items: list[Customer]
    total: int = Field(description="Total de registros que atendem ao filtro (todas as páginas).")
    offset: int
    limit: int


# --------------------------------------------------------------------------- #
# Simulação de financiamento
# --------------------------------------------------------------------------- #
class LoanSimulationRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"principal": 25000.0, "annual_rate_percent": 12.0, "months": 36}}
    )

    principal: Money = Field(gt=0, max_digits=11, decimal_places=2, description="Valor financiado.")
    annual_rate_percent: Decimal = Field(
        ge=0, le=100, max_digits=7, decimal_places=4, description="Taxa nominal anual em % (ex.: 12 = 12% a.a.)."
    )
    months: int = Field(ge=1, le=360, description="Prazo em meses.")


class LoanSimulation(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "principal": 25000.0,
                "annual_rate_percent": 12.0,
                "months": 36,
                "monthly_rate_percent": 1.0,
                "installment": 830.36,
                "total_paid": 29892.96,
                "total_interest": 4892.96,
            }
        }
    )

    principal: Money
    annual_rate_percent: Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]
    months: int
    monthly_rate_percent: Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]
    installment: Money = Field(description="Valor da parcela (Tabela Price).")
    total_paid: Money
    total_interest: Money


# --------------------------------------------------------------------------- #
# Conversão genérica de registros
# --------------------------------------------------------------------------- #
class DecodeRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "copybook": "01 REG.\n   05 REG-ID PIC 9(4).\n   05 REG-NOME PIC X(10).\n   05 REG-VALOR PIC S9(5)V99 SIGN LEADING SEPARATE.",
                "record": "0042MARIA     +0012345",
                "strip_prefix": "REG-",
            }
        }
    )

    copybook: str = Field(max_length=20_000, description="Texto do copybook COBOL (um registro 01).")
    record: str = Field(max_length=100_000, description="Registro de largura fixa (uma linha).")
    strip_prefix: str = Field(default="", max_length=20, description="Prefixo removido dos nomes (REG- -> chave 'id').")
    numbers_as_strings: bool = Field(default=False, description="Devolve decimais como string (precisão exata).")


class DecodeResponse(BaseModel):
    layout: str
    record_size: int
    data: dict[str, Any]


class EncodeRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "copybook": "01 REG.\n   05 REG-ID PIC 9(4).\n   05 REG-NOME PIC X(10).\n   05 REG-VALOR PIC S9(5)V99 SIGN LEADING SEPARATE.",
                "data": {"id": 42, "nome": "MARIA", "valor": 123.45},
                "strip_prefix": "REG-",
            }
        }
    )

    copybook: str = Field(max_length=20_000)
    data: dict[str, Any]
    strip_prefix: str = Field(default="", max_length=20)


class EncodeResponse(BaseModel):
    layout: str
    record_size: int
    record: str


# --------------------------------------------------------------------------- #
# Monitoramento
# --------------------------------------------------------------------------- #
class OperationItem(BaseModel):
    timestamp: str
    request_id: str
    program: str
    outcome: str = Field(description="ok | business_error | failed | timeout | unavailable")
    cobol_status: str | None = None
    duration_ms: float
    error: str | None = None


class OperationsResponse(BaseModel):
    items: list[OperationItem]


class ProgramSummary(BaseModel):
    calls: int
    avg_ms: float
    p95_ms: float
    max_ms: float
    outcomes: dict[str, int]


class SummaryResponse(BaseModel):
    uptime_seconds: float
    window_size: int
    programs: dict[str, ProgramSummary]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    uptime_seconds: float


class ReadinessResponse(BaseModel):
    status: Literal["ready", "degraded"]
    checks: dict[str, bool]

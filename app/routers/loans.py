from __future__ import annotations

from fastapi import APIRouter, Depends, Security

from app.routers.common import AUTH_ERRORS, LEGACY_ERRORS, VALIDATION_ERROR, get_loan_service
from app.schemas import LoanSimulation, LoanSimulationRequest
from app.security import Principal, authenticate
from app.services.loans import LoanService

router = APIRouter(prefix="/api/v1/loans", tags=["Financiamento (LOANCALC)"])


@router.post(
    "/simulations",
    response_model=LoanSimulation,
    summary="Simular financiamento (Tabela Price)",
    responses={**AUTH_ERRORS, **LEGACY_ERRORS, **VALIDATION_ERROR},
)
def simulate_loan(
    payload: LoanSimulationRequest,
    _: Principal = Security(authenticate, scopes=["loans:simulate"]),
    service: LoanService = Depends(get_loan_service),
) -> LoanSimulation:
    """Executa a rotina **LOANCALC**: cálculo financeiro puro, feito em aritmética decimal COBOL.

    `parcela = principal · i · (1+i)ⁿ / ((1+i)ⁿ − 1)`, com `i = taxa anual / 12`.
    O total pago é `parcela × meses` (parcelas arredondadas a 2 casas).
    """
    return service.simulate(payload)

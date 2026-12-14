"""Serviço de financiamento: expõe a rotina LOANCALC."""

from __future__ import annotations

from app.cobol.runner import CobolRunner
from app.schemas import LoanSimulation, LoanSimulationRequest
from app.services.customers import first_record, raise_for_status


class LoanService:
    def __init__(self, runner: CobolRunner) -> None:
        self.runner = runner

    def simulate(self, data: LoanSimulationRequest) -> LoanSimulation:
        result = self.runner.call(
            "loancalc",
            {
                "principal": data.principal,
                "annual_rate": data.annual_rate_percent,
                "months": data.months,
            },
        )
        raise_for_status(result.status, result.message)
        rec = first_record(result)
        return LoanSimulation(
            principal=data.principal,
            annual_rate_percent=data.annual_rate_percent,
            months=data.months,
            monthly_rate_percent=rec["monthly_rate"] * 100,
            installment=rec["installment"],
            total_paid=rec["total_paid"],
            total_interest=rec["total_interest"],
        )

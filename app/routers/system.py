from __future__ import annotations

import hmac
import time

from fastapi import APIRouter, Query, Request, Response, Security
from fastapi.responses import PlainTextResponse

from app import __version__
from app.errors import APIError
from app.routers.common import AUTH_ERRORS
from app.schemas import HealthResponse, OperationsResponse, ReadinessResponse, SummaryResponse
from app.security import Principal, authenticate

ops_router = APIRouter(tags=["Operação"])
monitoring_router = APIRouter(prefix="/api/v1/monitoring", tags=["Monitoramento"])


@ops_router.get("/health", response_model=HealthResponse, summary="Liveness")
def health(request: Request) -> HealthResponse:
    """O processo está de pé? (não verifica dependências)."""
    return HealthResponse(
        status="ok",
        version=__version__,
        uptime_seconds=round(time.time() - request.app.state.telemetry.started_at, 3),
    )


@ops_router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness",
    responses={503: {"model": ReadinessResponse, "description": "Alguma dependência não está pronta."}},
)
def ready(request: Request, response: Response) -> ReadinessResponse:
    """Verifica executáveis COBOL, copybooks e arquivo de dados."""
    checks = request.app.state.runner.check_ready()
    is_ready = all(checks.values())
    if not is_ready:
        response.status_code = 503
    return ReadinessResponse(status="ready" if is_ready else "degraded", checks=checks)


@ops_router.get(
    "/metrics",
    response_class=PlainTextResponse,
    summary="Métricas Prometheus",
    responses={200: {"content": {"text/plain": {}}, "description": "Formato de exposição do Prometheus."}},
)
def metrics(request: Request) -> PlainTextResponse:
    """Contadores e histogramas de HTTP e de chamadas COBOL.

    Se `LB_METRICS_TOKEN` estiver definido, exige `Authorization: Bearer <token>`.
    """
    token = request.app.state.settings.metrics_token
    provided = request.headers.get("authorization", "").encode("utf-8", errors="replace")
    if token and not hmac.compare_digest(provided, f"Bearer {token}".encode()):
        raise APIError(401, "unauthorized", "Token de métricas inválido.", headers={"WWW-Authenticate": "Bearer"})
    body = request.app.state.telemetry.render_metrics()
    return PlainTextResponse(body, media_type="text/plain; version=0.0.4; charset=utf-8")


@monitoring_router.get(
    "/operations",
    response_model=OperationsResponse,
    summary="Últimas chamadas ao COBOL",
    responses=AUTH_ERRORS,
)
def operations(
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    program: str | None = Query(None, description="Ex.: custinq, loancalc."),
    outcome: str | None = Query(None, description="ok | business_error | failed | timeout | unavailable | busy"),
    _: Principal = Security(authenticate, scopes=["monitoring:read"]),
) -> OperationsResponse:
    """Buffer circular com programa, duração, status COBOL e `request_id` de cada execução."""
    items = request.app.state.telemetry.operations.recent(limit=limit, program=program, outcome=outcome)
    return OperationsResponse(items=items)


@monitoring_router.get(
    "/summary",
    response_model=SummaryResponse,
    summary="Resumo por programa (média, p95, resultados)",
    responses=AUTH_ERRORS,
)
def summary(
    request: Request,
    _: Principal = Security(authenticate, scopes=["monitoring:read"]),
) -> SummaryResponse:
    telemetry = request.app.state.telemetry
    data = telemetry.operations.summary()
    return SummaryResponse(
        uptime_seconds=round(time.time() - telemetry.started_at, 3),
        window_size=data["window_size"],
        programs=data["programs"],
    )

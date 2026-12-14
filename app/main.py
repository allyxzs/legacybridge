"""Aplicação FastAPI do LegacyBridge.

Execução::

    uvicorn app.main:create_app --factory --port 8000
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.cobol.copybook import RecordError
from app.cobol.runner import (
    CobolBusyError,
    CobolError,
    CobolRunner,
    CobolTimeoutError,
    CobolUnavailableError,
)
from app.config import Settings, get_settings
from app.errors import APIError
from app.observability.context import get_request_id, request_id_var
from app.observability.logging import configure_logging
from app.observability.metrics import Telemetry
from app.routers import auth, convert, customers, loans, system
from app.security import AuthService
from app.services.customers import CustomerService
from app.services.loans import LoanService

logger = logging.getLogger("legacybridge")

_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")
_QUIET_PATHS = {"/health", "/ready", "/metrics"}
_KNOWN_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

DESCRIPTION = """
**LegacyBridge** expõe rotinas **COBOL (GnuCOBOL)** como uma **API REST** moderna, sem reescrever o legado.

### Como funciona
1. A API valida a requisição (Pydantic) e a **converte para um registro de largura fixa** definido por um *copybook*.
2. Executa o programa COBOL (`stdin → stdout`).
3. Lê o cabeçalho de status + registros de detalhe e os **converte para JSON**.

### Autenticação
* **Bearer JWT** — obtenha em `POST /auth/token` (botão **Authorize** abaixo).
* **X-API-Key** — para integrações servidor-a-servidor.

Cada endpoint exige um **escopo** (ex.: `customers:read`).

### Erros
Todo erro segue o formato `{"error": {"code", "message", "request_id", "details"}}`.
Guarde o `request_id`: ele também aparece nos logs e em `/api/v1/monitoring/operations`.
"""

TAGS = [
    {"name": "Autenticação", "description": "Emissão de tokens JWT."},
    {
        "name": "Clientes (CUSTINQ · CUSTLIST · CUSTADD · CUSTDOC)",
        "description": "Registros de 101 bytes do arquivo legado.",
    },
    {"name": "Financiamento (LOANCALC)", "description": "Cálculo financeiro executado em COBOL."},
    {"name": "Conversão de registros", "description": "Decodifica/codifica registros usando qualquer copybook."},
    {"name": "Monitoramento", "description": "Operações recentes e estatísticas por programa."},
    {"name": "Operação", "description": "Health checks e métricas Prometheus."},
]


def _error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": get_request_id()}
    if details is not None:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status_code, headers=headers)


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def api_error_handler(request: Request, exc: APIError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, details=exc.details, headers=exc.headers)

    @app.exception_handler(CobolError)
    async def cobol_error_handler(request: Request, exc: CobolError) -> JSONResponse:
        logger.error(
            "falha técnica em rotina legada",
            exc_info=exc,
            extra={"stderr": getattr(exc, "stderr", None), "path": request.url.path},
        )
        if isinstance(exc, CobolTimeoutError):
            return _error_response(504, "legacy_timeout", "A rotina legada excedeu o tempo limite.")
        if isinstance(exc, CobolBusyError):
            return _error_response(
                503, "legacy_busy", "Muitas execuções simultâneas. Tente novamente.", headers={"Retry-After": "2"}
            )
        if isinstance(exc, CobolUnavailableError):
            return _error_response(503, "legacy_unavailable", "A rotina legada está indisponível.")
        return _error_response(502, "legacy_error", "A rotina legada falhou. Informe o request_id ao suporte.")

    @app.exception_handler(RecordError)
    async def record_error_handler(request: Request, exc: RecordError) -> JSONResponse:
        return _error_response(422, "unprocessable_record", str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path")),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        return _error_response(422, "validation_error", "Dados da requisição inválidos.", details=details)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        message = str(exc.detail) if exc.status_code != 404 else "Recurso não encontrado."
        return _error_response(exc.status_code, code, message, headers=getattr(exc, "headers", None))


def _register_middleware(app: FastAPI, settings: Settings, telemetry: Telemetry) -> None:
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
            expose_headers=["X-Request-ID"],
        )

    @app.middleware("http")
    async def observability(request: Request, call_next: Any) -> Any:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            try:
                response = await call_next(request)
                status_code = response.status_code
            except Exception:  # erro não tratado: nunca vaza stack trace ao cliente
                logger.exception("erro não tratado", extra={"method": request.method, "path": request.url.path})
                response = _error_response(500, "internal_error", "Erro interno. Informe o request_id ao suporte.")

            response.headers["X-Request-ID"] = request_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            if request.url.path.startswith(("/api/", "/auth/")):
                response.headers["Cache-Control"] = "no-store"
            return response
        finally:
            duration = time.perf_counter() - started
            route = request.scope.get("route")
            path_template = getattr(route, "path", None) or "unmatched"
            # Método inventado pelo cliente não pode criar série nova na
            # métrica a cada requisição (cardinalidade sem limite).
            method = request.method if request.method in _KNOWN_METHODS else "OTHER"
            telemetry.http_requests.inc(method=method, path=path_template, status=str(status_code))
            telemetry.http_duration.observe(duration, method=method, path=path_template)
            principal = getattr(request.state, "principal", None)
            level = logging.DEBUG if request.url.path in _QUIET_PATHS and status_code < 400 else logging.INFO
            logger.log(
                level,
                "http_request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "route": path_template,
                    "status": status_code,
                    "duration_ms": round(duration * 1000, 3),
                    "client_ip": request.client.host if request.client else None,
                    "client_id": principal.client_id if principal else None,
                },
            )
            request_id_var.reset(token)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    telemetry = Telemetry(settings.operations_buffer, version=__version__)
    runner = CobolRunner(settings, telemetry)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        failing = [name for name, ok in runner.check_ready().items() if not ok]
        if failing:
            logger.warning("iniciando com dependências ausentes", extra={"failing_checks": failing})
        logger.info("legacybridge iniciado", extra={"version": __version__, "env": settings.env})
        yield
        logger.info("legacybridge finalizado")

    description = DESCRIPTION
    if not settings.is_production:
        description += (
            "\nEm desenvolvimento existe o cliente `demo-client` / `demo-secret` "
            "(chave de API `demo-api-key`).\n"
        )
    app = FastAPI(
        title="LegacyBridge",
        summary="Integração entre COBOL e APIs REST",
        description=description,
        version=__version__,
        openapi_tags=TAGS,
        contact={"name": "LegacyBridge"},
        license_info={"name": "MIT"},
        lifespan=lifespan,
        swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
    )
    app.state.settings = settings
    app.state.telemetry = telemetry
    app.state.runner = runner
    app.state.auth = AuthService(settings)
    app.state.customers = CustomerService(runner)
    app.state.loans = LoanService(runner)

    _register_exception_handlers(app)
    _register_middleware(app, settings, telemetry)

    app.include_router(auth.router)
    app.include_router(customers.router)
    app.include_router(loans.router)
    app.include_router(convert.router)
    app.include_router(system.monitoring_router)
    app.include_router(system.ops_router)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    return app

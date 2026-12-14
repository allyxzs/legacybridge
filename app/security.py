"""Autenticação e autorização.

Dois mecanismos, ambos com escopos:

* **JWT Bearer** - o cliente troca ``client_id``/``client_secret`` em
  ``POST /auth/token`` (OAuth2 *password flow* - funciona com o botão
  "Authorize" do Swagger) e envia ``Authorization: Bearer <token>``.
* **API Key** - cabeçalho ``X-API-Key`` para integrações servidor-a-servidor.
"""

from __future__ import annotations

import hmac
import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer, SecurityScopes

from app.config import ALL_SCOPES, ClientCredential, Settings
from app.errors import APIError

logger = logging.getLogger("legacybridge.security")

SCOPE_DESCRIPTIONS = {
    "customers:read": "Consultar e listar clientes",
    "customers:write": "Cadastrar clientes",
    "loans:simulate": "Simular financiamentos",
    "tools:convert": "Converter registros COBOL <-> JSON",
    "monitoring:read": "Ler operações e métricas resumidas",
}
assert set(SCOPE_DESCRIPTIONS) == set(ALL_SCOPES)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token", scopes=SCOPE_DESCRIPTIONS, auto_error=False)
api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False, description="Chave de API para integrações.")


@dataclass(frozen=True)
class Principal:
    client_id: str
    scopes: frozenset[str]
    method: str  # "jwt" | "api_key"


def _unauthorized(message: str) -> APIError:
    return APIError(401, "unauthorized", message, headers={"WWW-Authenticate": "Bearer"})


def _safe_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


class LoginThrottle:
    """Limita tentativas de login malsucedidas (janela deslizante em memória)."""

    #: Teto de chaves rastreadas: sem ele, falhas com client_id/ip
    #: inventados fariam o dicionário crescer sem limite (DoS de memória).
    MAX_KEYS = 4096

    def __init__(self, max_failures: int = 5, window_seconds: float = 60.0) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            if key not in self._failures and len(self._failures) >= self.MAX_KEYS:
                self._evict(now)
            self._prune(key, now).append(now)

    def _evict(self, now: float) -> None:
        """Descarta chaves expiradas; se ainda cheio, as mais antigas."""
        expired = [k for k, q in self._failures.items() if not q or now - q[-1] > self.window]
        for k in expired:
            del self._failures[k]
        while len(self._failures) >= self.MAX_KEYS:
            self._failures.pop(next(iter(self._failures)))

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class AuthService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.throttle = LoginThrottle()

    # -- emissão de token ----------------------------------------------------
    def authenticate_client(self, client_id: str, client_secret: str, ip: str) -> ClientCredential:
        key = f"{ip}|{client_id}"
        if self.throttle.blocked(key):
            raise APIError(
                429, "too_many_attempts", "Muitas tentativas. Aguarde um minuto.", headers={"Retry-After": "60"}
            )
        match: ClientCredential | None = None
        for client in self.settings.clients:  # percorre todos: tempo independente do resultado
            id_ok = _safe_equals(client.client_id, client_id)
            secret_ok = _safe_equals(client.client_secret, client_secret)
            if id_ok and secret_ok:
                match = client
        if match is None:
            self.throttle.record_failure(key)
            raise _unauthorized("Credenciais inválidas.")
        self.throttle.reset(key)
        return match

    def issue_token(self, client: ClientCredential, requested_scopes: list[str]) -> tuple[str, list[str]]:
        if requested_scopes:
            denied = sorted(set(requested_scopes) - set(client.scopes))
            if denied:
                raise APIError(403, "insufficient_scope", f"Escopos não permitidos para este cliente: {denied}")
            granted = sorted(set(requested_scopes))
        else:
            granted = sorted(client.scopes)
        now = int(time.time())
        claims = {
            "sub": client.client_id,
            "scopes": granted,
            "iat": now,
            "exp": now + self.settings.token_ttl_seconds,
            "jti": uuid.uuid4().hex,
        }
        token = jwt.encode(claims, self.settings.jwt_secret, algorithm=self.settings.jwt_algorithm)
        return token, granted

    # -- validação -----------------------------------------------------------
    def principal_from_token(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self.settings.jwt_secret,
                algorithms=[self.settings.jwt_algorithm],
                options={"require": ["exp", "iat", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise _unauthorized("Token expirado.") from exc
        except jwt.PyJWTError as exc:
            raise _unauthorized("Token inválido.") from exc
        scopes = claims.get("scopes", [])
        if not isinstance(scopes, list):
            raise _unauthorized("Token inválido.")
        # O token só vale enquanto o cliente existir na configuração, e os
        # escopos efetivos são a interseção com os atuais do cliente:
        # remover um cliente ou reduzir seus escopos revoga o acesso na
        # hora, sem esperar o token expirar.
        client = next((c for c in self.settings.clients if c.client_id == claims["sub"]), None)
        if client is None:
            raise _unauthorized("Token inválido.")
        effective = frozenset(map(str, scopes)) & frozenset(client.scopes)
        return Principal(client_id=client.client_id, scopes=effective, method="jwt")

    def principal_from_api_key(self, api_key: str) -> Principal | None:
        found: ClientCredential | None = None
        for client in self.settings.clients:
            if client.api_key and _safe_equals(client.api_key, api_key):
                found = client
        if found is None:
            return None
        return Principal(client_id=found.client_id, scopes=frozenset(found.scopes), method="api_key")


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth


def authenticate(
    security_scopes: SecurityScopes,
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    api_key: str | None = Depends(api_key_scheme),
    auth: AuthService = Depends(get_auth_service),
) -> Principal:
    """Dependência usada com ``Security(authenticate, scopes=[...])``."""
    telemetry = request.app.state.telemetry
    principal: Principal | None = None
    if token:
        try:
            principal = auth.principal_from_token(token)
        except APIError:
            telemetry.auth_failures.inc(reason="invalid_token")
            raise
    elif api_key:
        principal = auth.principal_from_api_key(api_key)
        if principal is None:
            telemetry.auth_failures.inc(reason="invalid_api_key")
            raise _unauthorized("Chave de API inválida.")
    else:
        telemetry.auth_failures.inc(reason="missing_credentials")
        raise _unauthorized("Credenciais ausentes. Use Bearer token ou X-API-Key.")

    missing = [s for s in security_scopes.scopes if s not in principal.scopes]
    if missing:
        telemetry.auth_failures.inc(reason="insufficient_scope")
        logger.warning(
            "acesso negado por escopo",
            extra={"client_id": principal.client_id, "missing_scopes": missing, "path": request.url.path},
        )
        raise APIError(403, "insufficient_scope", f"Escopo necessário: {', '.join(missing)}")
    request.state.principal = principal
    return principal

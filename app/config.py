"""Configuração via variáveis de ambiente (prefixo ``LB_``)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEV_JWT_SECRET = "dev-only-secret-change-me-before-production-0123456789"

ALL_SCOPES: tuple[str, ...] = (
    "customers:read",
    "customers:write",
    "loans:simulate",
    "tools:convert",
    "monitoring:read",
)


class ConfigError(RuntimeError):
    """Configuração inválida ou insegura."""


@dataclass(frozen=True)
class ClientCredential:
    client_id: str
    client_secret: str
    scopes: tuple[str, ...]
    api_key: str | None = None


@dataclass(frozen=True)
class Settings:
    env: str
    base_dir: Path
    cobol_bin_dir: Path
    copybook_dir: Path
    customer_file: Path
    log_dir: Path
    log_level: str
    jwt_secret: str
    jwt_algorithm: str
    token_ttl_seconds: int
    cobol_timeout_seconds: float
    max_concurrency: int
    queue_timeout_seconds: float
    operations_buffer: int
    cors_origins: tuple[str, ...]
    metrics_token: str | None
    clients: tuple[ClientCredential, ...]

    @property
    def is_production(self) -> bool:
        return self.env.lower() in {"production", "prod"}


def _parse_clients(raw: str) -> tuple[ClientCredential, ...]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"LB_CLIENTS não é um JSON válido: {exc}") from exc
    if not isinstance(data, list) or not data:
        raise ConfigError("LB_CLIENTS deve ser uma lista JSON com ao menos um cliente")
    clients = []
    for item in data:
        try:
            scopes = tuple(item.get("scopes") or ALL_SCOPES)
            unknown = set(scopes) - set(ALL_SCOPES)
            if unknown:
                raise ConfigError(f"escopos desconhecidos em LB_CLIENTS: {sorted(unknown)}")
            clients.append(
                ClientCredential(
                    client_id=item["client_id"],
                    client_secret=item["client_secret"],
                    scopes=scopes,
                    api_key=item.get("api_key"),
                )
            )
        except (KeyError, AttributeError, TypeError) as exc:
            raise ConfigError(
                "cada cliente em LB_CLIENTS precisa de client_id e client_secret"
            ) from exc
    return tuple(clients)


def load_settings(environ: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if environ is None else environ)
    base_dir = Path(env.get("LB_BASE_DIR") or Path(__file__).resolve().parents[1])
    cobol_dir = Path(env.get("LB_COBOL_DIR") or base_dir / "cobol")
    app_env = env.get("LB_ENV", "development")
    is_prod = app_env.lower() in {"production", "prod"}

    jwt_secret = env.get("LB_JWT_SECRET", DEV_JWT_SECRET)
    if is_prod and (jwt_secret == DEV_JWT_SECRET or len(jwt_secret) < 32):
        raise ConfigError(
            "Em produção defina LB_JWT_SECRET com pelo menos 32 caracteres aleatórios."
        )

    raw_clients = env.get("LB_CLIENTS")
    if raw_clients:
        clients = _parse_clients(raw_clients)
    elif is_prod:
        raise ConfigError("Em produção defina LB_CLIENTS (lista JSON de clientes).")
    else:
        clients = (
            ClientCredential(
                client_id="demo-client",
                client_secret="demo-secret",
                scopes=ALL_SCOPES,
                api_key="demo-api-key",
            ),
        )

    origins = tuple(o.strip() for o in env.get("LB_CORS_ORIGINS", "").split(",") if o.strip())

    return Settings(
        env=app_env,
        base_dir=base_dir,
        cobol_bin_dir=Path(env.get("LB_COBOL_BIN_DIR") or cobol_dir / "bin"),
        copybook_dir=Path(env.get("LB_COPYBOOK_DIR") or cobol_dir / "copybooks"),
        customer_file=Path(env.get("LB_CUSTOMER_FILE") or cobol_dir / "data" / "customers.dat"),
        log_dir=Path(env.get("LB_LOG_DIR") or base_dir / "logs"),
        log_level=env.get("LB_LOG_LEVEL", "INFO").upper(),
        jwt_secret=jwt_secret,
        jwt_algorithm="HS256",
        token_ttl_seconds=int(env.get("LB_TOKEN_TTL_SECONDS", "3600")),
        cobol_timeout_seconds=float(env.get("LB_COBOL_TIMEOUT_SECONDS", "10")),
        max_concurrency=int(env.get("LB_MAX_CONCURRENCY", "8")),
        queue_timeout_seconds=float(env.get("LB_QUEUE_TIMEOUT_SECONDS", "5")),
        operations_buffer=int(env.get("LB_OPERATIONS_BUFFER", "500")),
        cors_origins=origins,
        metrics_token=env.get("LB_METRICS_TOKEN") or None,
        clients=clients,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()

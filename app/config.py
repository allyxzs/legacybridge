"""Configuração via variáveis de ambiente (prefixo ``LB_``).

Tudo é validado na partida: ambiente desconhecido, cliente malformado,
número fora da faixa ou nível de log inválido derrubam a aplicação com
``ConfigError`` em vez de degradarem em silêncio (o caso clássico era
``LB_ENV=prodution`` cair no modo development, com cliente demo e segredo
público, sem nenhum aviso).
"""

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

_KNOWN_ENVS = {"development", "dev", "test", "production", "prod"}
_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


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


def _require_text(item: dict, key: str, *, required: bool = True) -> str | None:
    value = item.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"LB_CLIENTS: '{key}' deve ser um texto não vazio")
    return value


def _parse_clients(raw: str) -> tuple[ClientCredential, ...]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"LB_CLIENTS não é um JSON válido: {exc}") from exc
    if not isinstance(data, list) or not data:
        raise ConfigError("LB_CLIENTS deve ser uma lista JSON com ao menos um cliente")
    clients: list[ClientCredential] = []
    seen_ids: set[str] = set()
    seen_keys: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            raise ConfigError("cada cliente em LB_CLIENTS deve ser um objeto JSON")
        client_id = _require_text(item, "client_id")
        client_secret = _require_text(item, "client_secret")
        api_key = _require_text(item, "api_key", required=False)
        assert client_id is not None and client_secret is not None
        if client_id in seen_ids:
            raise ConfigError(f"LB_CLIENTS: client_id duplicado: {client_id!r}")
        seen_ids.add(client_id)
        if api_key is not None:
            if api_key in seen_keys:
                raise ConfigError("LB_CLIENTS: api_key duplicada entre clientes")
            seen_keys.add(api_key)
        # "scopes" ausente = todos (compatibilidade); "scopes": [] é uma
        # decisão explícita e significa NENHUM escopo.
        raw_scopes = item.get("scopes", list(ALL_SCOPES))
        if not isinstance(raw_scopes, list) or not all(
            isinstance(s, str) for s in raw_scopes
        ):
            raise ConfigError("LB_CLIENTS: 'scopes' deve ser uma lista de textos")
        unknown = set(raw_scopes) - set(ALL_SCOPES)
        if unknown:
            raise ConfigError(f"escopos desconhecidos em LB_CLIENTS: {sorted(unknown)}")
        clients.append(
            ClientCredential(
                client_id=client_id,
                client_secret=client_secret,
                scopes=tuple(dict.fromkeys(raw_scopes)),
                api_key=api_key,
            )
        )
    return tuple(clients)


def _parse_int(env: dict[str, str], name: str, default: str, *, minimum: int, maximum: int) -> int:
    raw = env.get(name, default)
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} deve ser um inteiro (recebido: {raw!r})") from None
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} deve estar entre {minimum} e {maximum} (recebido: {value})")
    return value


def _parse_float(
    env: dict[str, str], name: str, default: str, *, minimum: float, maximum: float
) -> float:
    raw = env.get(name, default)
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} deve ser um número (recebido: {raw!r})") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise ConfigError(f"{name} deve ser um número finito (recebido: {raw!r})")
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} deve estar entre {minimum} e {maximum} (recebido: {value})")
    return value


def load_settings(environ: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if environ is None else environ)
    base_dir = Path(env.get("LB_BASE_DIR") or Path(__file__).resolve().parents[1])
    cobol_dir = Path(env.get("LB_COBOL_DIR") or base_dir / "cobol")
    app_env = env.get("LB_ENV", "development").strip().lower()
    if app_env not in _KNOWN_ENVS:
        raise ConfigError(
            f"LB_ENV desconhecido: {app_env!r} (use development, test ou production)"
        )
    is_prod = app_env in {"production", "prod"}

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
    if is_prod and "*" in origins:
        raise ConfigError(
            "LB_CORS_ORIGINS='*' não é aceito em produção; liste as origens da sua SPA."
        )

    log_level = env.get("LB_LOG_LEVEL", "INFO").strip().upper()
    if log_level not in _LOG_LEVELS:
        raise ConfigError(
            f"LB_LOG_LEVEL inválido: {log_level!r} (use {', '.join(sorted(_LOG_LEVELS))})"
        )

    return Settings(
        env=app_env,
        base_dir=base_dir,
        cobol_bin_dir=Path(env.get("LB_COBOL_BIN_DIR") or cobol_dir / "bin"),
        copybook_dir=Path(env.get("LB_COPYBOOK_DIR") or cobol_dir / "copybooks"),
        customer_file=Path(env.get("LB_CUSTOMER_FILE") or cobol_dir / "data" / "customers.dat"),
        log_dir=Path(env.get("LB_LOG_DIR") or base_dir / "logs"),
        log_level=log_level,
        jwt_secret=jwt_secret,
        jwt_algorithm="HS256",
        token_ttl_seconds=_parse_int(
            env, "LB_TOKEN_TTL_SECONDS", "3600", minimum=60, maximum=86_400
        ),
        cobol_timeout_seconds=_parse_float(
            env, "LB_COBOL_TIMEOUT_SECONDS", "10", minimum=0.1, maximum=300
        ),
        max_concurrency=_parse_int(env, "LB_MAX_CONCURRENCY", "8", minimum=1, maximum=128),
        queue_timeout_seconds=_parse_float(
            env, "LB_QUEUE_TIMEOUT_SECONDS", "5", minimum=0, maximum=300
        ),
        operations_buffer=_parse_int(
            env, "LB_OPERATIONS_BUFFER", "500", minimum=1, maximum=100_000
        ),
        cors_origins=origins,
        metrics_token=env.get("LB_METRICS_TOKEN") or None,
        clients=clients,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()

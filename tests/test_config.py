"""Configuração: nada degrada em silêncio (ambiente, clientes, números)."""

import pytest

from app.config import ALL_SCOPES, ConfigError, load_settings


def test_empty_scopes_means_no_scopes_not_all():
    settings = load_settings(
        {"LB_CLIENTS": '[{"client_id":"a","client_secret":"b","scopes":[]}]'}
    )
    assert settings.clients[0].scopes == ()


def test_missing_scopes_keeps_all_for_compatibility():
    settings = load_settings({"LB_CLIENTS": '[{"client_id":"a","client_secret":"b"}]'})
    assert settings.clients[0].scopes == ALL_SCOPES


@pytest.mark.parametrize(
    "clients",
    [
        '[{"client_id":"a","client_secret":"b"},{"client_id":"a","client_secret":"c"}]',
        '[{"client_id":"a","client_secret":"b","api_key":"k"},'
        '{"client_id":"c","client_secret":"d","api_key":"k"}]',
        '[{"client_id":123,"client_secret":"b"}]',
        '[{"client_id":"a","client_secret":""}]',
        '[{"client_id":"a","client_secret":"b","api_key":42}]',
        '[{"client_id":"a","client_secret":"b","scopes":"customers:read"}]',
        '[{"client_id":"a","client_secret":"b","scopes":["voar"]}]',
        '["nao-e-objeto"]',
        "[]",
    ],
)
def test_malformed_clients_are_rejected(clients):
    with pytest.raises(ConfigError):
        load_settings({"LB_CLIENTS": clients})


def test_unknown_env_does_not_fall_back_to_development():
    with pytest.raises(ConfigError, match="LB_ENV"):
        load_settings({"LB_ENV": "prodution"})


@pytest.mark.parametrize(
    "env",
    [
        {"LB_TOKEN_TTL_SECONDS": "abc"},
        {"LB_TOKEN_TTL_SECONDS": "-5"},
        {"LB_TOKEN_TTL_SECONDS": "999999999"},
        {"LB_MAX_CONCURRENCY": "0"},
        {"LB_COBOL_TIMEOUT_SECONDS": "inf"},
        {"LB_COBOL_TIMEOUT_SECONDS": "0"},
        {"LB_QUEUE_TIMEOUT_SECONDS": "-1"},
        {"LB_OPERATIONS_BUFFER": "0"},
        {"LB_LOG_LEVEL": "CHATTY"},
    ],
)
def test_numeric_and_log_settings_are_validated(env):
    with pytest.raises(ConfigError):
        load_settings(env)


def test_cors_wildcard_rejected_in_production():
    with pytest.raises(ConfigError, match="CORS"):
        load_settings(
            {
                "LB_ENV": "production",
                "LB_JWT_SECRET": "x" * 40,
                "LB_CLIENTS": '[{"client_id":"a","client_secret":"b"}]',
                "LB_CORS_ORIGINS": "*",
            }
        )
    # Fora de produção continua permitido (desenvolvimento local).
    assert load_settings({"LB_CORS_ORIGINS": "*"}).cors_origins == ("*",)

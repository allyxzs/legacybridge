import pytest

pytest.importorskip("fastapi")

from app.config import ConfigError, load_settings  # noqa: E402
from app.errors import APIError  # noqa: E402
from app.security import AuthService  # noqa: E402


def test_token_roundtrip_and_scopes():
    auth = AuthService(load_settings({}))
    client = auth.authenticate_client("demo-client", "demo-secret", "1.2.3.4")
    token, scopes = auth.issue_token(client, ["customers:read"])
    assert scopes == ["customers:read"]
    assert auth.principal_from_token(token).scopes == frozenset({"customers:read"})


def test_tampered_token_rejected():
    auth = AuthService(load_settings({}))
    client = auth.authenticate_client("demo-client", "demo-secret", "1.2.3.4")
    token, _ = auth.issue_token(client, [])
    with pytest.raises(APIError):
        auth.principal_from_token(token[:-2] + "xx")


def test_brute_force_is_throttled():
    auth = AuthService(load_settings({}))
    for _ in range(5):
        with pytest.raises(APIError):
            auth.authenticate_client("demo-client", "errada", "9.9.9.9")
    with pytest.raises(APIError) as info:
        auth.authenticate_client("demo-client", "demo-secret", "9.9.9.9")
    assert info.value.status_code == 429


def test_production_requires_strong_secrets():
    with pytest.raises(ConfigError):
        load_settings({"LB_ENV": "production"})
    with pytest.raises(ConfigError):
        load_settings({"LB_ENV": "production", "LB_JWT_SECRET": "curto", "LB_CLIENTS": '[{"client_id":"a","client_secret":"b"}]'})

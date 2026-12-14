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


def test_token_of_removed_client_is_rejected():
    import time

    import jwt as pyjwt

    auth = AuthService(load_settings({}))
    ghost = pyjwt.encode(
        {
            "sub": "fantasma",
            "scopes": ["customers:read"],
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
        },
        auth.settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(APIError):
        auth.principal_from_token(ghost)


def test_token_scopes_are_intersected_with_current_client_scopes():
    settings = load_settings(
        {"LB_CLIENTS": '[{"client_id":"a","client_secret":"b","scopes":["customers:read"]}]'}
    )
    auth = AuthService(settings)
    # Token antigo, emitido quando o cliente tinha mais escopos.
    from app.config import ClientCredential

    old_client = ClientCredential("a", "b", ("customers:read", "customers:write"))
    token, _ = auth.issue_token(old_client, [])
    assert auth.principal_from_token(token).scopes == frozenset({"customers:read"})


def test_login_throttle_memory_is_bounded():
    from app.security import LoginThrottle

    throttle = LoginThrottle()
    for i in range(LoginThrottle.MAX_KEYS * 3):
        throttle.record_failure(f"1.2.3.4|user{i}")
    assert len(throttle._failures) <= LoginThrottle.MAX_KEYS

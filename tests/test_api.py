"""Testes ponta a ponta da API (exigem fastapi + httpx; usam o COBOL de referência ou real)."""



def test_health_and_ready(client):
    assert client.get("/health").json()["status"] == "ok"
    ready = client.get("/ready")
    assert ready.status_code == 200 and ready.json()["status"] == "ready"


def test_request_id_is_echoed_and_generated(client):
    assert len(client.get("/health").headers["x-request-id"]) >= 8
    assert client.get("/health", headers={"X-Request-ID": "meu-id-12345"}).headers["x-request-id"] == "meu-id-12345"


def test_requires_authentication(client):
    resp = client.get("/api/v1/customers/1")
    assert resp.status_code == 401
    body = resp.json()["error"]
    assert body["code"] == "unauthorized" and body["request_id"]
    assert resp.headers["www-authenticate"] == "Bearer"


def test_bad_credentials_and_invalid_token(client):
    assert client.post("/auth/token", data={"username": "demo-client", "password": "x"}).status_code == 401
    assert client.get("/api/v1/customers/1", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401


def test_api_key_works(client):
    resp = client.get("/api/v1/customers/1", headers={"X-API-Key": "demo-api-key"})
    assert resp.status_code == 200
    assert client.get("/api/v1/customers/1", headers={"X-API-Key": "errada"}).status_code == 401


def test_scopes_are_enforced(client):
    token = client.post(
        "/auth/token", data={"username": "demo-client", "password": "demo-secret", "scope": "customers:read"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/customers/1", headers=headers).status_code == 200
    denied = client.post("/api/v1/loans/simulations", headers=headers, json={"principal": 1000, "annual_rate_percent": 10, "months": 12})
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "insufficient_scope"


def test_get_customer_converts_record_to_json(client, auth_headers):
    resp = client.get("/api/v1/customers/1", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {
        "id": 1,
        "name": "Ana Beatriz Souza",
        "document": "11144477735",
        "email": "ana.souza@example.com",
        "balance": 15230.5,
        "status": "ACTIVE",
        "customer_since": "2019-03-12",
    }


def test_customer_not_found_is_404(client, auth_headers):
    resp = client.get("/api/v1/customers/4242", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json()["error"]["details"]["cobol_status"] == "04"


def test_list_with_pagination_and_filter(client, auth_headers):
    page = client.get("/api/v1/customers?limit=5&offset=10", headers=auth_headers).json()
    assert page["total"] == 12 and len(page["items"]) == 2
    blocked = client.get("/api/v1/customers?status=BLOCKED", headers=auth_headers).json()
    assert blocked["total"] == 1 and blocked["items"][0]["status"] == "BLOCKED"
    assert client.get("/api/v1/customers?limit=1000", headers=auth_headers).status_code == 422
    assert client.get("/api/v1/customers?status=XYZ", headers=auth_headers).status_code == 422


def test_create_customer_then_duplicate(client, auth_headers):
    payload = {"name": "Roberta Menezes", "document": "98765432100", "email": "roberta@example.com", "balance": 250.0}
    created = client.post("/api/v1/customers", headers=auth_headers, json=payload)
    assert created.status_code == 201
    assert created.headers["location"] == f"/api/v1/customers/{created.json()['id']}"
    assert created.json()["balance"] == 250.0 and created.json()["status"] == "ACTIVE"
    dup = client.post("/api/v1/customers", headers=auth_headers, json=payload)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "conflict"


def test_create_customer_validation(client, auth_headers):
    bad = client.post("/api/v1/customers", headers=auth_headers, json={"name": "A", "document": "12", "email": "x"})
    assert bad.status_code == 422
    fields = {d["field"] for d in bad.json()["error"]["details"]}
    assert {"name", "document", "email"} <= fields


def test_name_too_long_in_bytes_is_422_not_500(client, auth_headers):
    payload = {"name": "é" * 20, "document": "98765432100", "email": "a@b.co"}  # 20 chars = 40 bytes
    assert client.post("/api/v1/customers", headers=auth_headers, json=payload).status_code == 422


def test_loan_simulation(client, auth_headers):
    resp = client.post(
        "/api/v1/loans/simulations", headers=auth_headers,
        json={"principal": 25000, "annual_rate_percent": 12, "months": 36},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["installment"] == 830.36 and body["total_paid"] == 29892.96
    assert body["total_interest"] == 4892.96 and body["monthly_rate_percent"] == 1.0


def test_convert_roundtrip(client, auth_headers):
    copybook = "01 REG.\n 05 REG-ID PIC 9(4).\n 05 REG-NOME PIC X(10).\n 05 REG-VALOR PIC S9(5)V99 SIGN LEADING SEPARATE."
    enc = client.post("/api/v1/convert/encode", headers=auth_headers,
                      json={"copybook": copybook, "strip_prefix": "REG-", "data": {"id": 42, "nome": "MARIA", "valor": 123.45}})
    assert enc.status_code == 200 and enc.json()["record"] == "0042MARIA     +0012345"
    dec = client.post("/api/v1/convert/decode", headers=auth_headers,
                      json={"copybook": copybook, "strip_prefix": "REG-", "record": enc.json()["record"]})
    assert dec.json()["data"] == {"id": 42, "nome": "MARIA", "valor": 123.45}
    exact = client.post("/api/v1/convert/decode", headers=auth_headers,
                        json={"copybook": copybook, "strip_prefix": "REG-", "record": enc.json()["record"], "numbers_as_strings": True})
    assert exact.json()["data"]["valor"] == "123.45"


def test_convert_invalid_copybook_is_422(client, auth_headers):
    resp = client.post("/api/v1/convert/decode", headers=auth_headers,
                       json={"copybook": "01 R.\n 05 A PIC S9(5) COMP.", "record": "x"})
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "invalid_copybook"


def test_monitoring_and_metrics(client, auth_headers):
    client.get("/api/v1/customers/1", headers=auth_headers)
    client.get("/api/v1/customers/4242", headers=auth_headers)
    ops = client.get("/api/v1/monitoring/operations?program=custinq", headers=auth_headers).json()["items"]
    assert {o["outcome"] for o in ops} == {"ok", "business_error"}
    summary = client.get("/api/v1/monitoring/summary", headers=auth_headers).json()
    assert summary["programs"]["custinq"]["calls"] == 2
    metrics = client.get("/metrics").text
    assert 'legacybridge_cobol_calls_total{outcome="ok",program="custinq"}' in metrics or "legacybridge_cobol_calls_total" in metrics
    assert 'path="/api/v1/customers/{customer_id}"' in metrics


def test_unknown_route_uses_standard_error_body(client):
    resp = client.get("/nao-existe")
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "not_found"


def test_openapi_documents_security_and_endpoints(client):
    spec = client.get("/openapi.json").json()
    assert "/api/v1/customers/{customer_id}" in spec["paths"]
    schemes = spec["components"]["securitySchemes"]
    assert any(v["type"] == "oauth2" for v in schemes.values())
    assert any(v["type"] == "apiKey" for v in schemes.values())
    assert client.get("/docs").status_code == 200


def test_get_customer_by_document(client, auth_headers):
    resp = client.get("/api/v1/customers/by-document/11144477735", headers=auth_headers)
    assert resp.status_code == 200 and resp.json()["name"] == "Ana Beatriz Souza"
    cnpj = client.get("/api/v1/customers/by-document/11222333000181", headers=auth_headers)
    assert cnpj.status_code == 200 and cnpj.json()["id"] == 4
    assert client.get("/api/v1/customers/by-document/00000000000", headers=auth_headers).status_code == 404
    assert client.get("/api/v1/customers/by-document/123", headers=auth_headers).status_code == 422


def test_convert_layout_inspection(client, auth_headers):
    copybook = "01 REG.\n 05 REG-ID PIC 9(4).\n 05 REG-VALOR PIC S9(5)V99 COMP-3."
    resp = client.post(
        "/api/v1/convert/layout", headers=auth_headers,
        json={"copybook": copybook, "strip_prefix": "REG-"},
    )
    body = resp.json()
    assert resp.status_code == 200 and body["record_size"] == 8 and body["binary"] is True
    valor = body["fields"][1]
    assert valor == {
        "name": "REG-VALOR", "key": "valor", "type": "numeric", "pic": "S9(5)V99",
        "usage": "comp-3", "offset": 4, "length": 4, "scale": 2, "signed": True,
    }


def test_convert_comp3_via_base64(client, auth_headers):
    copybook = "01 REG.\n 05 REG-ID PIC 9(4).\n 05 REG-VALOR PIC S9(5)V99 COMP-3."
    enc = client.post(
        "/api/v1/convert/encode", headers=auth_headers,
        json={"copybook": copybook, "strip_prefix": "REG-",
              "data": {"id": 42, "valor": -123.45}},
    )
    assert enc.status_code == 200
    import base64

    raw = base64.b64decode(enc.json()["record_base64"])
    assert raw == b"0042" + bytes.fromhex("0012345d")
    dec = client.post(
        "/api/v1/convert/decode", headers=auth_headers,
        json={"copybook": copybook, "strip_prefix": "REG-",
              "record": enc.json()["record_base64"], "record_encoding": "base64"},
    )
    assert dec.json()["data"] == {"id": 42, "valor": -123.45}
    bad = client.post(
        "/api/v1/convert/decode", headers=auth_headers,
        json={"copybook": copybook, "record": "!!!nao-e-base64!!!",
              "record_encoding": "base64"},
    )
    assert bad.status_code == 422


def test_convert_decode_batch_isolates_bad_records(client, auth_headers):
    copybook = "01 REG.\n 05 REG-ID PIC 9(4).\n 05 REG-NOME PIC X(6)."
    resp = client.post(
        "/api/v1/convert/decode-batch", headers=auth_headers,
        json={
            "copybook": copybook, "strip_prefix": "REG-",
            "records": ["0001ANA   ", "XXXXQUEBRA", "0002BIA   \n"],
        },
    )
    body = resp.json()
    assert body["total"] == 3 and body["succeeded"] == 2 and body["failed"] == 1
    assert body["results"][0]["data"] == {"id": 1, "nome": "ANA"}
    assert body["results"][1]["ok"] is False and body["results"][1]["error"]


def test_create_customer_strips_name_and_enforces_pic_ceiling(client, auth_headers):
    payload = {"name": "  Roberta Menezes  ", "document": "98765432100",
               "email": " roberta@example.com ", "balance": 250.0}
    created = client.post("/api/v1/customers", headers=auth_headers, json=payload)
    assert created.status_code == 201
    assert created.json()["name"] == "Roberta Menezes"
    assert created.json()["email"] == "roberta@example.com"
    too_big = client.post(
        "/api/v1/customers", headers=auth_headers,
        json={"name": "Rico Demais", "document": "98765432101",
              "email": "rico@example.com", "balance": 1_000_000_000},
    )
    assert too_big.status_code == 422
    assert {d["field"] for d in too_big.json()["error"]["details"]} == {"balance"}
    loan = client.post(
        "/api/v1/loans/simulations", headers=auth_headers,
        json={"principal": 1_000_000_000, "annual_rate_percent": 12, "months": 36},
    )
    assert loan.status_code == 422


def test_invented_http_method_does_not_create_metric_series(client):
    client.request("FOO123", "/health")
    metrics = client.get("/metrics").text
    assert "FOO123" not in metrics
    assert 'method="OTHER"' in metrics


def test_production_openapi_does_not_advertise_demo_credentials(tmp_path):
    from fastapi.testclient import TestClient

    from app.config import load_settings
    from app.main import create_app
    from tests.conftest import make_env

    settings = load_settings(
        make_env(
            tmp_path,
            LB_ENV="production",
            LB_JWT_SECRET="x" * 40,
            LB_CLIENTS='[{"client_id":"web","client_secret":"segredo","scopes":["customers:read"]}]',
        )
    )
    with TestClient(create_app(settings)) as prod_client:
        description = prod_client.get("/openapi.json").json()["info"]["description"]
    assert "demo-client" not in description

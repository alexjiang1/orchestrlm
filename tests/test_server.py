from fastapi.testclient import TestClient

from nexus.server import APP_MODEL_ID, ChatCompletionRequest, app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_config_is_redacted() -> None:
    response = client.get("/api/config")
    assert response.status_code == 200
    payload = response.json()
    assert "admin-" not in payload.get("cloud_api_key", "")
    assert payload.get("cloud_api_key") in {"", "********"}


def test_models_exposes_only_real_gateway_model() -> None:
    response = client.get("/v1/models")
    assert response.status_code == 200
    assert [model["id"] for model in response.json()["data"]] == [APP_MODEL_ID]


def test_chat_request_has_validation() -> None:
    response = client.post("/v1/chat/completions", json={"model": APP_MODEL_ID, "messages": []})
    assert response.status_code == 422


def test_unknown_model_is_rejected() -> None:
    response = client.post(
        "/v1/chat/completions",
        json={"model": "not-real", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert response.status_code == 404


def test_security_headers_are_present() -> None:
    response = client.get("/healthz")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_reasoning_defaults_to_internal_and_hidden() -> None:
    request = ChatCompletionRequest(messages=[{"role": "user", "content": "hello"}])
    assert request.reasoning.enabled is True
    assert request.reasoning.visible is False
    assert request.response_mode == "auto"

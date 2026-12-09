import asyncio

from httpx import ASGITransport, AsyncClient

from app.main import app


def request(method: str, path: str, **kwargs):
    async def send():
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def test_versioned_health_uses_typed_response_and_request_id() -> None:
    response = request(
        "GET", "/api/v1/health", headers={"X-Request-ID": "test-trace-42"}
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "devia-api"}
    assert response.headers["x-request-id"] == "test-trace-42"


def test_invalid_request_id_is_replaced_with_safe_generated_id() -> None:
    response = request(
        "GET", "/api/v1/health", headers={"X-Request-ID": "contains spaces"}
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"]
    assert " " not in response.headers["x-request-id"]


def test_not_found_uses_stable_error_envelope() -> None:
    response = request(
        "GET", "/api/v1/missing", headers={"X-Request-ID": "missing-route"}
    )

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Not Found",
            "details": None,
        },
        "request_id": "missing-route",
    }
    assert response.headers["x-request-id"] == "missing-route"


def test_openapi_documents_the_shared_error_envelope() -> None:
    health_responses = app.openapi()["paths"]["/api/v1/health"]["get"]["responses"]

    assert health_responses["404"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/ErrorEnvelope")
    assert health_responses["422"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/ErrorEnvelope")

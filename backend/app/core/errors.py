"""Stable, secret-safe API error envelope helpers."""

from typing import Any, Literal

from starlette.requests import Request

ErrorCode = Literal[
    "provider_unavailable",
    "budget_exhausted",
    "invalid_input",
    "not_found",
    "conflict",
    "research_partial",
    "request_rejected",
    "internal_error",
]


def status_error_code(status_code: int) -> ErrorCode:
    if status_code == 404:
        return "not_found"
    if status_code == 409:
        return "conflict"
    if status_code == 422:
        return "invalid_input"
    if status_code >= 500:
        return "internal_error"
    return "request_rejected"


def safe_status_message(status_code: int) -> str:
    return {
        400: "The request is invalid.",
        401: "Authentication is required.",
        403: "The request is not permitted.",
        404: "Not Found",
        409: "The request conflicts with the current resource state.",
        422: "Request validation failed.",
        429: "Too many requests.",
        503: "The service is temporarily unavailable.",
    }.get(status_code, "The request could not be completed.")


def error_envelope(
    request: Request,
    *,
    code: ErrorCode,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {"code": code, "message": message, "details": details},
        "request_id": request.state.request_id,
    }

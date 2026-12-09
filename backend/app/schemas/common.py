"""Common response contracts for the versioned API."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.core.errors import ErrorCode


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    service: Literal["devia-api"]


class ApiError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    message: str
    details: dict[str, Any] | None = None


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: ApiError
    request_id: str


API_ERROR_RESPONSES = {
    status_code: {"model": ErrorEnvelope, "description": description}
    for status_code, description in {
        400: "The request is invalid.",
        404: "The requested resource was not found.",
        409: "The request conflicts with the current resource state.",
        422: "Request validation failed.",
        500: "An unexpected server error occurred.",
        503: "The service is temporarily unavailable.",
    }.items()
}

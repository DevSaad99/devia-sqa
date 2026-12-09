from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import router as v1_router
from app.core.errors import error_envelope, safe_status_message, status_error_code
from app.core.request_id import RequestIdMiddleware

app = FastAPI(title="DEVIA API", version="0.1.0")
app.add_middleware(RequestIdMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request, exc: RequestValidationError
) -> JSONResponse:
    issues = [
        {"location": list(error["loc"]), "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=error_envelope(
            request,
            code="invalid_input",
            message="Request validation failed.",
            details={"issues": issues},
        ),
        headers={"X-Request-ID": request.state.request_id},
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request, exc: StarletteHTTPException) -> JSONResponse:
    code = status_error_code(exc.status_code)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_envelope(
            request, code=code, message=safe_status_message(exc.status_code)
        ),
        headers={**(exc.headers or {}), "X-Request-ID": request.state.request_id},
    )


@app.exception_handler(Exception)
async def unexpected_exception_handler(request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=error_envelope(
            request,
            code="internal_error",
            message="An unexpected server error occurred.",
        ),
        headers={"X-Request-ID": request.state.request_id},
    )


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report that the API process is ready to serve requests."""
    return {"status": "ok", "service": "devia-api"}


app.include_router(v1_router, prefix="/api/v1")

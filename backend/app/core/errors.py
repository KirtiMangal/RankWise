from typing import Any
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.core.middleware import get_request_id


PROBLEM_MEDIA_TYPE = "application/problem+json"

ERROR_TITLES = {
    400: ("invalid_request", "Bad Request"),
    401: ("authentication_required", "Unauthorized"),
    403: ("forbidden", "Forbidden"),
    404: ("not_found", "Not Found"),
    409: ("conflict", "Conflict"),
    410: ("opportunity_closed", "Gone"),
    413: ("file_too_large", "Payload Too Large"),
    422: ("validation_failed", "Unprocessable Entity"),
    429: ("rate_limited", "Too Many Requests"),
    500: ("internal_error", "Internal Server Error"),
}


class ProblemException(Exception):
    """Domain/HTTP error rendered as RFC 9457 application/problem+json."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        code: str | None = None,
        title: str | None = None,
        type_uri: str | None = None,
        field_errors: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        default_code, default_title = ERROR_TITLES.get(status_code, ("error", "Error"))
        self.status_code = status_code
        self.code = code or default_code
        self.title = title or default_title
        self.detail = detail
        self.type_uri = type_uri or f"https://rankwise.local/errors/{self.code}"
        self.field_errors = field_errors
        self.headers = headers or {}
        super().__init__(detail)


def problem_response(
    *,
    status_code: int,
    code: str,
    title: str,
    detail: str,
    type_uri: str | None = None,
    field_errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {
        "type": type_uri or f"https://rankwise.local/errors/{code}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "code": code,
        "requestId": get_request_id(),
    }
    if field_errors:
        payload["fieldErrors"] = field_errors
    return JSONResponse(
        status_code=status_code,
        content=payload,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemException)
    async def handle_problem_exception(_: Request, exc: ProblemException) -> JSONResponse:
        return problem_response(
            status_code=exc.status_code,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
            type_uri=exc.type_uri,
            field_errors=exc.field_errors,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        field_errors = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", []) if part != "body")
            field_errors.append({"field": loc or "request", "message": err.get("msg", "Invalid value")})
        return problem_response(
            status_code=422,
            code="validation_failed",
            title="Validation Failed",
            detail="Request validation failed.",
            field_errors=field_errors,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_: Request, exc: HTTPException) -> JSONResponse:
        default_code, default_title = ERROR_TITLES.get(exc.status_code, ("error", "Error"))
        return problem_response(
            status_code=exc.status_code,
            code=default_code,
            title=default_title,
            detail=str(exc.detail),
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, __: Exception) -> JSONResponse:
        return problem_response(
            status_code=500,
            code="internal_error",
            title="Internal Server Error",
            detail="An unexpected error occurred.",
        )

import logging

from fastapi import FastAPI, Request, Response, status
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.services.errors import (
    AgentStateError,
    GitMissingError,
    InvalidConfigError,
    InvalidLibraryError,
    LibraryConflictError,
    OutOfScopeError,
    UnknownLibraryRunError,
)

STATUS_CODES: dict[type[Exception], int] = {
    AgentStateError: status.HTTP_409_CONFLICT,
    GitMissingError: status.HTTP_503_SERVICE_UNAVAILABLE,
    InvalidConfigError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    InvalidLibraryError: status.HTTP_409_CONFLICT,
    LibraryConflictError: status.HTTP_409_CONFLICT,
    UnknownLibraryRunError: status.HTTP_404_NOT_FOUND,
}

MAX_REASON = 500  # characters logged, since a request can list thousands of paths

logger = logging.getLogger(__name__)


def add_error_handlers(app: FastAPI) -> None:
    """Turn service errors into HTTP responses, shaped like FastAPI's own `{"detail": ...}`, and log refusals."""

    def handle_service_error(request: Request, error: Exception) -> JSONResponse:
        _log_refusal(request, str(error))
        return JSONResponse({"detail": str(error)}, STATUS_CODES[type(error)])

    for error_type in STATUS_CODES:
        app.add_exception_handler(error_type, handle_service_error)

    @app.exception_handler(OutOfScopeError)
    def handle_out_of_scope_error(request: Request, error: OutOfScopeError) -> JSONResponse:
        paths = [str(path) for path in error.paths]
        _log_refusal(request, f"{error}: {', '.join(paths)}")
        return JSONResponse({"detail": {"message": str(error), "paths": paths}}, status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, error: HTTPException) -> Response:
        _log_refusal(request, str(error.detail))
        return await http_exception_handler(request, error)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        _log_refusal(request, "; ".join(problem["msg"] for problem in error.errors()))
        return await request_validation_exception_handler(request, error)


def _log_refusal(request: Request, reason: str) -> None:
    """Only requests that change something: a failed read blocks nothing."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        logger.warning("Refused %s %s: %s", request.method, request.url.path, " ".join(reason.split())[:MAX_REASON])

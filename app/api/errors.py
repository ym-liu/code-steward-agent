from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.services.errors import (
    AgentStateError,
    GitMissingError,
    InvalidConfigError,
    InvalidLibraryError,
    LibraryConflictError,
    OutOfScopeError,
    UnknownLibraryRunError,
)


def add_error_handlers(app: FastAPI) -> None:
    """Turn service errors into HTTP responses, shaped like FastAPI's own `{"detail": ...}`."""

    @app.exception_handler(AgentStateError)
    def handle_agent_state_error(_request: Request, error: AgentStateError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(InvalidConfigError)
    def handle_invalid_config_error(_request: Request, error: InvalidConfigError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(OutOfScopeError)
    def handle_out_of_scope_error(_request: Request, error: OutOfScopeError) -> JSONResponse:
        detail = {"message": str(error), "paths": [str(path) for path in error.paths]}
        return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(InvalidLibraryError)
    def handle_invalid_library_error(_request: Request, error: InvalidLibraryError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(LibraryConflictError)
    def handle_library_conflict_error(_request: Request, error: LibraryConflictError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_409_CONFLICT)

    @app.exception_handler(UnknownLibraryRunError)
    def handle_unknown_library_run_error(_request: Request, error: UnknownLibraryRunError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_404_NOT_FOUND)

    @app.exception_handler(GitMissingError)
    def handle_git_missing_error(_request: Request, error: GitMissingError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status.HTTP_503_SERVICE_UNAVAILABLE)

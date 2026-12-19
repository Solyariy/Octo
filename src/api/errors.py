"""Maps `src.services.errors` to HTTP answers with the same `{"detail": ...}` body that
`HTTPException` gives, so routes call services and never translate errors themselves."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette import status

from src.services.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    ServiceError,
    UnauthorizedError,
)

STATUS_BY_ERROR: dict[type[ServiceError], int] = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    ConflictError: status.HTTP_409_CONFLICT,
    InvalidInputError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    UnauthorizedError: status.HTTP_401_UNAUTHORIZED,
}


async def _service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    code = next(
        (code for cls, code in STATUS_BY_ERROR.items() if isinstance(exc, cls)),
        status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
    return JSONResponse(status_code=code, content={"detail": exc.message})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _service_error_handler)

"""`GET /health`: liveness probe for compose and `make smoke`; needs no credentials."""

from fastapi import APIRouter
from starlette import status

health_router = APIRouter(tags=["health"])


@health_router.get("/health", status_code=status.HTTP_200_OK)
async def get_health():
    return dict(ok=True)

"""`X-API-Key` auth for service-to-service routes (`/api/recipes`), separate from user JWTs."""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from starlette import status

from src.settings import main_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(key: Annotated[str | None, Security(api_key_header)]) -> None:
    expected = main_settings.RECIPE_API_KEY
    if expected is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Recipe API disabled: RECIPE_API_KEY is not set",
        )
    if not key or not secrets.compare_digest(
        key.encode(),
        expected.get_secret_value().encode(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key",
        )


ApiKeyDep = Depends(require_api_key)

__all__ = ["ApiKeyDep", "require_api_key"]

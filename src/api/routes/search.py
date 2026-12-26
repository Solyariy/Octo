"""`GET /search`: semantic search over the caller's processed posts (user JWT).

The logic lives in `src.services.use_cases.search.SearchService`; this route maps query params to it.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi_filter import FilterDepends
from fastapi_pagination import Params

from src.api.auth.dependencies import CurrentUserDep
from src.api.dependencies import SearchServiceDep
from src.api.responses import SearchPage
from src.db.qdrant.filters import PointFilter

search_router = APIRouter(tags=["search"])


@search_router.get("/search", response_model=SearchPage)
async def get_search(
        q: Annotated[
            str,
            Query(
                min_length=1,
                max_length=512,
                description="Text query",
            ),
        ],
        user_info: CurrentUserDep,
        service: SearchServiceDep,
        point_filter: Annotated[PointFilter, FilterDepends(PointFilter)],
        params: Annotated[Params, Depends()],
) -> SearchPage:
    """Semantic search over the user's processed posts; filters apply inside Qdrant."""
    raw = params.to_raw_params().as_limit_offset()
    items = await service.search(
        user=user_info,
        query=q,
        point_filter=point_filter,
        limit=raw.limit,
        offset=raw.offset,
    )
    return SearchPage.create(items, params=params)

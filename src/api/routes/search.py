"""`GET /search`: semantic search over the caller's processed posts (user JWT).

Flow: check the page depth → embed `q` → rank posts in Qdrant (filters applied there) →
hydrate them from Postgres, dropping any row deleted since it was indexed.
"""

import asyncio
from typing import Annotated
from uuid import UUID

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi_filter import FilterDepends
from fastapi_pagination import Params
from starlette import status

from src.api.auth.dependencies import CurrentUserDep
from src.api.dependencies import EmbedderDep, PostgresManagerDep, QdrantManagerDep
from src.api.responses import SearchHit, SearchPage
from src.db.qdrant.filters import PointFilter
from src.db.qdrant.models import get_collection
from src.embedders.locks import EMBED_LOCK
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.services.omni_pipeline import OmniPipeline
from src.utils.logs import Logger

search_router = APIRouter(tags=["search"])

# Qdrant groups have no offset, so each page re-ranks everything before it; cap the depth.
SEARCH_MAX_DEPTH = 1000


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
        pg_manager: PostgresManagerDep,
        qdrant_manager: QdrantManagerDep,
        embedder: EmbedderDep,
        point_filter: Annotated[PointFilter, FilterDepends(PointFilter)],
        params: Annotated[Params, Depends()],
) -> SearchPage:
    """Semantic search over the user's processed posts; filters apply inside Qdrant."""
    Logger.info(
        "Searching posts",
        user_id=str(user_info.id),
        query_chars=len(q),
        filters=point_filter.model_dump(mode="json", exclude_none=True),
    )
    raw = params.to_raw_params().as_limit_offset()
    if raw.offset + raw.limit > SEARCH_MAX_DEPTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"page * size must not exceed {SEARCH_MAX_DEPTH}; narrow the filters instead",
        )

    query_vector = await asyncio.to_thread(
        _embed_query,
        embedder,
        q,
    )
    hits = await qdrant_manager.search_posts(
        collection=get_collection(OmniPipeline.EMBEDDER),
        query_vector=query_vector,
        user_info=user_info,
        point_filter=point_filter,
        limit=raw.limit,
        offset=raw.offset,
    )
    posts = await pg_manager.get_posts_by_ids(
        user_id=user_info.id, ids=[hit.post_id for hit in hits]
    )
    items = [
        SearchHit(
            post=posts[UUID(hit.post_id)],
            score=hit.score,
            modality=hit.modality,
            media_index=hit.media_index,
        )
        for hit in hits
        if UUID(hit.post_id) in posts
    ]
    return SearchPage.create(items, params=params)


def _embed_query(embedder: OmniEmbeddingManager, q: str) -> np.ndarray:
    """Blocking model call: run it in a thread. `EMBED_LOCK` serialises it with pipeline batches."""
    with EMBED_LOCK:
        return embedder.encode_text([q], prompt_name="SearchQuery")[0]

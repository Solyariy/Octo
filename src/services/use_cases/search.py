"""`SearchService`: semantic search over a user's processed posts.

Flow: check the page depth → embed the query → rank posts in Qdrant (filters applied there) →
hydrate them from Postgres, dropping any row deleted since it was indexed.
"""

import asyncio
from uuid import UUID

import numpy as np

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import UserInfo
from src.db.qdrant.filters import PointFilter
from src.db.qdrant.manager import QdrantManager
from src.db.qdrant.models import get_collection
from src.embedders.locks import EMBED_LOCK
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.services.errors import InvalidInputError
from src.services.pipelines.omni import OmniPipeline
from src.services.schemas import SearchHit
from src.utils.logs import LoggerMixin

# Qdrant groups have no offset, so each page re-ranks everything before it; cap the depth.
SEARCH_MAX_DEPTH = 1000


class SearchService(LoggerMixin):
    def __init__(
            self,
            pg_manager: PostgresManager,
            qdrant_manager: QdrantManager,
            embedder: OmniEmbeddingManager,
    ):
        self._pg = pg_manager
        self._qdrant = qdrant_manager
        self._embedder = embedder

    async def search(
            self,
            user: UserInfo,
            query: str,
            point_filter: PointFilter,
            limit: int,
            offset: int,
    ) -> list[SearchHit]:
        """The user's posts ranked by their best-matching point; `InvalidInputError` when
        `offset + limit` exceeds `SEARCH_MAX_DEPTH`."""
        self.log_info(
            "Searching posts",
            user_id=str(user.id),
            query_chars=len(query),
            filters=point_filter.model_dump(mode="json", exclude_none=True),
        )
        if offset + limit > SEARCH_MAX_DEPTH:
            raise InvalidInputError(
                f"page * size must not exceed {SEARCH_MAX_DEPTH}; narrow the filters instead"
            )

        query_vector = await asyncio.to_thread(self._embed_query, query)
        hits = await self._qdrant.search_posts(
            collection=get_collection(OmniPipeline.EMBEDDER),
            query_vector=query_vector,
            user_info=user,
            point_filter=point_filter,
            limit=limit,
            offset=offset,
        )
        posts = await self._pg.get_posts_by_ids(
            user_id=user.id,
            ids=[hit.post_id for hit in hits],
        )
        return [
            SearchHit(
                post=posts[UUID(hit.post_id)],
                score=hit.score,
                modality=hit.modality,
                media_index=hit.media_index,
            )
            for hit in hits
            if UUID(hit.post_id) in posts
        ]

    def _embed_query(self, query: str) -> np.ndarray:
        """Blocking model call: run it in a thread. `EMBED_LOCK` serialises it with pipeline
        batches."""
        with EMBED_LOCK:
            return self._embedder.encode_text([query], prompt_name="SearchQuery")[0]

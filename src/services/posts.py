"""`PostService`: a user's posts in lifecycle order: save urls, process every pending one, read
one back. Processing runs `OmniPipeline` on the `BackgroundRunner`, so callers return at once."""

from uuid import UUID

import aiohttp

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import Post, UserInfo
from src.db.qdrant.manager import QdrantManager
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.services.background import BackgroundRunner
from src.services.errors import NotFoundError
from src.services.omni_pipeline import OmniPipeline
from src.services.schemas import InputPost, ProcessingAccepted
from src.utils.annotations import StrUUID
from src.utils.logs import LoggerMixin
from src.utils.order import get_log_id

POST_NOT_FOUND = "Post not found"


class PostService(LoggerMixin):
    def __init__(
            self,
            pg_manager: PostgresManager,
            qdrant_manager: QdrantManager,
            aiohttp_client: aiohttp.ClientSession,
            embedder: OmniEmbeddingManager,
            runner: BackgroundRunner,
    ):
        self._pg = pg_manager
        self._pipeline = OmniPipeline(
            pg_manager=pg_manager,
            qdrant_manager=qdrant_manager,
            aiohttp_client=aiohttp_client,
            embedder=embedder,
        )
        self._runner = runner

    async def save(self, user: UserInfo, posts: list[InputPost]) -> list[Post]:
        """Insert as `PENDING`; urls already stored are skipped and absent from the result."""
        self.log_info(
            "Saving posts",
            user_id=str(user.id),
            count=len(posts),
            platforms=sorted({p.platform for p in posts}),
        )
        return await self._pg.insert_posts_bulk(posts, user)

    async def process_pending(self, user: UserInfo) -> ProcessingAccepted:
        """Claim the user's `PENDING` posts as one task and start processing them.

        `task_id` is None and `post_ids` empty when nothing was pending.
        """
        log_id = get_log_id()
        task_id, posts = await self._pg.claim_pending_posts(
            user_id=user.id,
            request_id=log_id,
        )
        if not posts:
            self.log_info("No pending posts to process", user_id=str(user.id))
            return ProcessingAccepted(log_id=log_id, post_ids=[])
        self.start_task(
            task_id,
            posts,
            user,
        )
        self.log_info(
            "Processing scheduled",
            user_id=str(user.id),
            task_id=str(task_id),
            posts=len(posts),
        )
        return ProcessingAccepted(
            log_id=log_id,
            task_id=str(task_id),
            post_ids=[str(p.id) for p in posts],
        )

    def start_task(
            self,
            task_id: UUID,
            posts: list[Post],
            user: UserInfo,
    ) -> None:
        """Run `OmniPipeline` on posts already claimed as task `task_id`, in the background."""
        self._runner.spawn(
            self._pipeline.run(
                task_id,
                posts,
                user,
            ),
            name=f"omni-pipeline-{task_id}",
        )

    async def get(self, user: UserInfo, post_id: StrUUID) -> Post:
        """The user's post; `NotFoundError` for a missing one and another user's alike."""
        post = await self._pg.get_post(user_id=user.id, post_id=post_id)
        if post is None:
            raise NotFoundError(POST_NOT_FOUND)
        return post

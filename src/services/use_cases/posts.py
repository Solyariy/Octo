"""`PostService`: a user's posts in lifecycle order: save urls, process every pending one, read
one back. Processing runs `OmniPipeline` on the `BackgroundRunner`, so callers return at once."""

import contextvars
from collections.abc import Awaitable, Callable
from uuid import UUID

import aiohttp
from aiogram import Bot

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import Post, UserInfo
from src.db.qdrant.manager import QdrantManager
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.enums import ProcessingStatus
from src.services.errors import NotFoundError
from src.services.pipelines.omni import OmniPipeline
from src.services.runtime.background import BackgroundRunner
from src.services.schemas import InputPost, PipelineStage, ProcessingAccepted
from src.services.use_cases.media import MediaService
from src.settings import LOG_ID
from src.utils.annotations import StrUUID
from src.utils.logs import LoggerMixin
from src.utils.order import get_log_id

POST_NOT_FOUND = "Post not found"
# Restarts that may pick the same task up again before its posts are marked failed.
MAX_RESUMES = 3

TaskListener = Callable[[UserInfo, UUID], Awaitable[None]]


class PostService(LoggerMixin):
    def __init__(
            self,
            pg_manager: PostgresManager,
            qdrant_manager: QdrantManager,
            aiohttp_client: aiohttp.ClientSession,
            embedder: OmniEmbeddingManager,
            runner: BackgroundRunner,
            media: MediaService,
            bot: Bot | None,
    ):
        self._pg = pg_manager
        self._pipeline = OmniPipeline(
            pg_manager=pg_manager,
            qdrant_manager=qdrant_manager,
            aiohttp_client=aiohttp_client,
            embedder=embedder,
            media=media,
            bot=bot,
        )
        self._runner = runner
        self._listeners: list[TaskListener] = []

    def on_task_finished(self, listener: TaskListener) -> None:
        """Call `listener(user, task_id)` after every task, whoever started it."""
        self._listeners.append(listener)

    async def save(self, user: UserInfo, posts: list[InputPost]) -> list[Post]:
        """Insert as `PENDING`; urls this user already saved are skipped, absent from the result."""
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

    async def process(
            self,
            user: UserInfo,
            post_id: UUID,
            status: ProcessingStatus,
    ) -> bool:
        """Claim one post, only if it is in `status`, and process it; False when it is not."""
        task_id, posts = await self._pg.claim_post(
            user_id=user.id,
            post_id=post_id,
            status=status,
            request_id=get_log_id(),
        )
        if not posts:
            return False
        self.start_task(
            task_id,
            posts,
            user,
        )
        return True

    def start_task(
            self,
            task_id: UUID,
            posts: list[Post],
            user: UserInfo,
    ) -> None:
        """Run `OmniPipeline` on posts already claimed as task `task_id`, in the background."""
        self._runner.spawn(
            self._run_task(
                task_id,
                posts,
                user,
            ),
            name=f"omni-pipeline-{task_id}",
        )

    async def _run_task(
            self,
            task_id: UUID,
            posts: list[Post],
            user: UserInfo,
    ) -> None:
        await self._pipeline.run(
            task_id,
            posts,
            user,
        )
        await self._notify(user, task_id)

    async def _notify(self, user: UserInfo, task_id: UUID) -> None:
        for listener in self._listeners:
            try:
                await listener(user, task_id)
            except Exception as e:
                self.log_error(
                    "Task listener failed",
                    error=e,
                    task_id=str(task_id),
                )

    async def resume_interrupted(self) -> None:
        """Run again every task a previous process left unfinished, under its original `log_id`.

        Called once at startup, after the task listeners are added and before anything else starts
        tasks: any `IN_PROCESS` post found then belongs to a process that is gone. Loaded posts go straight to embedding, and vector
        ids are fixed, so running a task twice is harmless. After `MAX_RESUMES` its posts fail
        instead (`POST /api/tasks/{id}/retry` still works).
        """
        for task in await self._pg.resume_interrupted_tasks():
            if task.resume_count > MAX_RESUMES:
                error = f"interrupted {task.resume_count} times by the service stopping"
                await self._pg.finish_task(
                    task_id=task.id,
                    succeeded=[],
                    failures={p.id: (PipelineStage.FINALIZE.value, error) for p in task.posts},
                )
                await self._notify(task.user, task.id)
                continue
            self.log_info(
                "Resuming interrupted task",
                task_id=str(task.id),
                request_id=task.request_id,
                posts=len(task.posts),
                resume_count=task.resume_count,
            )
            context = contextvars.copy_context()
            context.run(LOG_ID.set, task.request_id)
            context.run(
                self.start_task,
                task.id,
                task.posts,
                task.user,
            )

    async def get(self, user: UserInfo, post_id: StrUUID) -> Post:
        """The user's post; `NotFoundError` for a missing one and another user's alike."""
        post = await self._pg.get_post(user_id=user.id, post_id=post_id)
        if post is None:
            raise NotFoundError(POST_NOT_FOUND)
        return post

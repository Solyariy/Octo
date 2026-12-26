"""`OmniPipeline`: claimed posts -> stored caption and media -> vectors in Qdrant.

Loading (`LinkLoader`, `TelegramLoader`) puts everything a post has into lasting storage first; embedding reads only
that storage, so a post loaded once is never fetched from its platform again.
"""

import asyncio
import time
from collections import Counter
from uuid import UUID

import aiohttp
from aiogram import Bot

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import Post, UserInfo
from src.db.qdrant.manager import QdrantManager
from src.db.qdrant.models import get_collection
from src.db.qdrant.schemas import QdrantVector
from src.embedders.locks import EMBED_LOCK
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.embedders.models import EmbeddersEnum
from src.enums import Modality, Platform
from src.services.pipelines.loaders.link import LinkLoader
from src.services.pipelines.loaders.telegram import TelegramLoader
from src.services.pipelines.stages import PipelineStages, PostJob
from src.services.schemas import PipelineStage
from src.services.use_cases.media import MediaService


class OmniPipeline(PipelineStages):
    """Load (posts not loaded yet) -> embed (post by post) -> upsert to Qdrant -> set post status.

    Takes posts already claimed as `IN_PROCESS`. Failures are isolated per post: a post stops
    at its first failed stage and the rest continue. An exception escaping a stage fails every
    post still active. Every claimed post ends `SUCCESS` or `FAILED`, except when the run is
    cancelled: its posts stay `IN_PROCESS` and `PostService.resume_interrupted` runs them again.
    """

    EMBEDDER = EmbeddersEnum.GEMMA2_OMNI

    def __init__(
            self,
            pg_manager: PostgresManager,
            qdrant_manager: QdrantManager,
            aiohttp_client: aiohttp.ClientSession,
            embedder: OmniEmbeddingManager,
            media: MediaService,
            bot: Bot | None,
    ):
        """`embedder` is the app-scoped `EMBEDDER` instance, already loaded in the lifespan;
        without a `bot`, Telegram posts that are not loaded yet fail."""
        self.pg_manager = pg_manager
        self.qdrant_manager = qdrant_manager
        self.embedder = embedder
        self.media = media
        self.link_loader = LinkLoader(
            pg_manager=pg_manager,
            aiohttp_client=aiohttp_client,
            media=media,
        )
        self.telegram_loader = TelegramLoader(
            pg_manager=pg_manager,
            bot=bot,
            media=media,
        )

    async def run(
            self,
            task_id: UUID,
            posts: list[Post],
            user_info: UserInfo,
    ) -> None:
        """Never raises but on cancellation: it runs as a background task, so every outcome ends
        up in logs and DB."""
        jobs = [PostJob(post=post) for post in posts]
        to_load = [job for job in jobs if job.post.loaded_at is None]
        started = time.perf_counter()
        self.log_info(
            "Pipeline started",
            user_id=str(user_info.id),
            task_id=str(task_id),
            posts=len(jobs),
            already_loaded=len(jobs) - len(to_load),
            embedder=self.EMBEDDER.value,
        )
        try:
            uploads = [job for job in to_load if job.post.platform == Platform.TELEGRAM]
            links = [job for job in to_load if job.post.platform != Platform.TELEGRAM]
            if uploads:
                await self.telegram_loader.load(uploads)
            if links:
                await self.link_loader.load(links)
            async with self._stage(PipelineStage.EMBED, jobs):
                await self._embed(jobs)
            async with self._stage(PipelineStage.STORE, jobs):
                await self._store(jobs, user_info)
        except asyncio.CancelledError:
            self.log_warning(
                "Pipeline cancelled; its posts stay in_process until the next start",
                task_id=str(task_id),
                posts=len(jobs),
            )
            raise
        except Exception as e:
            self.log_error("Pipeline crashed outside a stage", error=e)
            for job in self._active(jobs):
                self._fail(
                    job,
                    PipelineStage.FINALIZE,
                    e,
                )
        await self._finalize(
            task_id,
            jobs,
            started,
        )

    async def _embed(self, jobs: list[PostJob]) -> None:
        """One model call per post: a broken file fails only its post, and searches waiting for
        `EMBED_LOCK` get in between posts."""
        for job in self._active(jobs):
            try:
                job.vectors = await self._embed_post(job.post)
            except Exception as e:
                self._fail(
                    job,
                    PipelineStage.EMBED,
                    e,
                )

    async def _embed_post(self, post: Post) -> list[QdrantVector]:
        items = [(Modality.TEXT, 0, post.text)] if post.text else []
        items += [
            (row.modality, row.media_index, str(self.media.local_path(row)))
            for row in await self.media.list_for_post(post.id)
        ]
        if not items:
            raise RuntimeError("Post is loaded but has no text or media stored")
        self.log_info(
            "Embedding post",
            post_id=str(post.id),
            by_modality=dict(Counter(str(modality) for modality, _, _ in items)),
        )
        inputs = [(modality, content) for modality, _, content in items]

        def encode():
            with EMBED_LOCK:
                return self.embedder.encode_inputs(inputs)

        # to_thread copies the context, so the manager's logs keep this request's log_id.
        embeddings = await asyncio.to_thread(encode)
        return [
            QdrantVector(
                post_id=str(post.id),
                platform=post.platform,
                modality=modality,
                media_index=media_index,
                created_at=post.created_at,
                vector=embedding,
            )
            for (modality, media_index, _), embedding in zip(
                items,
                embeddings,
                strict=True,
            )
        ]

    async def _store(self, jobs: list[PostJob], user_info: UserInfo) -> None:
        active = self._active(jobs)
        if not active:
            return
        await self.qdrant_manager.upsert_vectors(
            collection=get_collection(self.EMBEDDER),
            vectors=[vector for job in active for vector in job.vectors],
            user_info=user_info,
        )
        for job in active:
            job.stored = True

    async def _finalize(
            self,
            task_id: UUID,
            jobs: list[PostJob],
            started: float,
    ) -> None:
        for job in self._active(jobs):
            if job.incomplete:
                self._fail(
                    job,
                    PipelineStage.DOWNLOAD,
                    job.incomplete,
                )
        succeeded = [job.post.id for job in self._active(jobs)]
        failures = {
            job.post.id: (str(job.failed_stage), job.error or "unknown error")
            for job in jobs
            if not job.is_active
        }
        try:
            await self.pg_manager.finish_task(
                task_id=task_id,
                succeeded=succeeded,
                failures=failures,
            )
        except Exception as e:
            self.log_error(
                "Could not persist post statuses; rows stay in_process until the next start",
                error=e,
                task_id=str(task_id),
                post_ids=[str(job.post.id) for job in jobs],
            )
        self.log_info(
            "Pipeline finished",
            task_id=str(task_id),
            total=len(jobs),
            succeeded=len(succeeded),
            failed=len(failures),
            failed_by_stage=dict(
                Counter(str(job.failed_stage) for job in jobs if job.failed_stage)
            ),
            duration_ms=round((time.perf_counter() - started) * 1000),
        )

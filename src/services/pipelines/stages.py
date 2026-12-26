"""`PipelineStages` and `PostJob`: per-post pipeline state, stage span logging and failure handling,
shared by `OmniPipeline` and the loaders that feed it."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pydantic import BaseModel, Field

from src.db.postgres.schemas import Post
from src.db.qdrant.schemas import QdrantVector
from src.services.schemas import PipelineStage
from src.utils.basic import describe_error
from src.utils.logs import LoggerMixin


class PostJob(BaseModel):
    """Per-post pipeline state; a job stops at its first failed stage."""

    post: Post
    vectors: list[QdrantVector] = Field(default_factory=list)
    failed_stage: PipelineStage | None = None
    error: str | None = None
    # Which files could not be loaded, when others were: those are still embedded and stored, then
    # the post fails with this.
    incomplete: str | None = None
    stored: bool = False

    @property
    def is_active(self) -> bool:
        return self.failed_stage is None


class PipelineStages(LoggerMixin):
    @asynccontextmanager
    async def _stage(
            self,
            stage: PipelineStage,
            jobs: list[PostJob],
    ) -> AsyncIterator[None]:
        """Log the stage's span; a stage-wide exception fails every post still active."""
        active_before = len(self._active(jobs))
        started = time.perf_counter()
        self.log_info(
            "Stage started",
            stage=stage,
            active_posts=active_before,
        )
        try:
            yield
        except Exception as e:
            self.log_error(
                "Stage failed",
                error=e,
                stage=stage,
                active_posts=active_before,
            )
            for job in self._active(jobs):
                self._fail(
                    job,
                    stage,
                    e,
                )
        active_after = len(self._active(jobs))
        self.log_info(
            "Stage finished",
            stage=stage,
            active_posts=active_after,
            failed_in_stage=active_before - active_after,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )

    @staticmethod
    def _active(jobs: list[PostJob]) -> list[PostJob]:
        return [job for job in jobs if job.is_active]

    def _fail(
            self,
            job: PostJob,
            stage: PipelineStage,
            error: BaseException | str,
            **context,
    ) -> None:
        job.failed_stage = stage
        job.error = describe_error(error)
        self.log_warning(
            "Post failed",
            post_id=str(job.post.id),
            url=job.post.url,
            platform=job.post.platform,
            stage=stage,
            reason=job.error,
            error=error if isinstance(error, BaseException) else None,
            **context,
        )

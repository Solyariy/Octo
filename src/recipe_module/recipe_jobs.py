"""`RecipeParseWorker`: runs `recipe_parses` jobs one at a time and delivers their webhooks.

One worker task per process, owned by the app `lifespan`. Jobs run strictly in sequence because
llama-swap holds one model at a time; parallel parses would only thrash model swaps. Per job:
reuse an earlier result (unless `force`) → prepare the reel (disk cache, scrape only if missing)
→ `ParsePipeline.parse` in a thread → store → POST the webhook.
"""

import asyncio
import contextvars
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import aiohttp

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import RecipeParseJob
from src.enums import ProcessingStatus
from src.recipe_module.pipelines.base import ParsePipeline
from src.recipe_module.pipelines.configs import find_pipeline_config
from src.recipe_module.recipe.schemas import ParseResult
from src.recipe_module.recipe_webhook import deliver_webhook
from src.recipe_module.reels.store import prepare_reel
from src.settings import main_settings
from src.utils.basic import describe_error
from src.utils.logs import LoggerMixin

NO_RECIPE = "no_recipe: the pipeline produced no recipe"
# Back-off after an unexpected loop error (e.g. Postgres down), so the loop never spins.
ERROR_BACKOFF_S = 10


class RecipeParseWorker(LoggerMixin):
    def __init__(
            self,
            pg_manager: PostgresManager,
            aiohttp_client: aiohttp.ClientSession,
    ):
        self._pg = pg_manager
        self._session = aiohttp_client
        self._wake = asyncio.Event()
        # Built pipelines per (kind, models), reused across jobs; llama-swap's ttl unloads models.
        self._pipelines: dict[tuple, ParsePipeline] = {}

    def wake(self) -> None:
        """Called by `POST /api/recipes/parse` after inserting a job."""
        self._wake.set()

    @asynccontextmanager
    async def running(self) -> AsyncIterator["RecipeParseWorker"]:
        """Run the loop for the context's lifetime. A job cut off by shutdown stays `IN_PROCESS`
        and is re-queued on the next start."""
        task = asyncio.create_task(self._run(), name="recipe-parse-worker")
        try:
            yield self
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def _run(self) -> None:
        await self._recover()
        while True:
            # Clear before claiming: a wake() during the claim then survives to the wait below.
            self._wake.clear()
            try:
                job = await self._pg.claim_next_recipe_parse()
            except Exception as error:
                self.log_error(
                    "Claiming a recipe job failed",
                    error=describe_error(error),
                )
                await asyncio.sleep(ERROR_BACKOFF_S)
                continue
            if job is None:
                with suppress(TimeoutError):
                    await asyncio.wait_for(
                        self._wake.wait(),
                        timeout=main_settings.RECIPE_WORKER_POLL_S,
                    )
                continue
            # A fresh context gives each job its own `log_id` (bound by its first log line).
            await asyncio.create_task(self._process(job), context=contextvars.Context())

    async def _recover(self) -> None:
        """Re-queue jobs a previous process left `IN_PROCESS`; re-send interrupted webhooks."""
        try:
            requeued = await self._pg.requeue_stale_recipe_parses()
            undelivered = await self._pg.list_undelivered_recipe_parses()
        except Exception as error:
            self.log_error("Recipe job recovery failed", error=describe_error(error))
            return
        self.log_info(
            "Recipe worker started",
            requeued=requeued,
            undelivered=len(undelivered),
        )
        for job in undelivered:
            await asyncio.create_task(self._deliver(job), context=contextvars.Context())

    async def _process(self, job: RecipeParseJob) -> None:
        self.log_info(
            "Recipe job started",
            job_id=str(job.id),
            request_id=job.request_id,
            shortcode=job.shortcode,
            config=job.config,
        )
        try:
            job = await self._parse_or_reuse(job)
        except Exception as error:
            self.log_error(
                "Recipe job failed",
                job_id=str(job.id),
                error=describe_error(error),
            )
            try:
                job = await self._pg.finish_recipe_parse(
                    job.id,
                    status=ProcessingStatus.FAILED,
                    error=describe_error(error),
                )
            except Exception as db_error:
                # The row stays IN_PROCESS and is re-queued on the next start.
                self.log_error(
                    "Storing the failure failed",
                    error=describe_error(db_error),
                )
                return
        self.log_info(
            "Recipe job finished",
            job_id=str(job.id),
            status=job.status,
            reused=job.reused_from is not None,
        )
        await self._deliver(job)

    async def _parse_or_reuse(self, job: RecipeParseJob) -> RecipeParseJob:
        if not job.force:
            earlier = await self._pg.find_reusable_recipe_parse(
                shortcode=job.shortcode,
                config=job.config,
                force_av=job.force_av,
            )
            if earlier is not None:
                return await self._pg.finish_recipe_parse(
                    job.id,
                    status=ProcessingStatus.SUCCESS,
                    result=earlier.result,
                    reused_from=earlier.id,
                )
        result = await self._parse(job)
        return await self._pg.finish_recipe_parse(
            job.id,
            status=ProcessingStatus.SUCCESS if result.recipe else ProcessingStatus.FAILED,
            result=result,
            error=None if result.recipe else NO_RECIPE,
        )

    async def _parse(self, job: RecipeParseJob) -> ParseResult:
        reel = await prepare_reel(job.url, self._session)
        pipeline = self._pipeline(job.config)
        return await asyncio.to_thread(
            pipeline.parse,
            reel.video,
            reel.caption,
            force_av=job.force_av,
        )

    def _pipeline(self, config: str) -> ParsePipeline:
        # Re-read the YAML per job so config edits apply without a restart.
        named = find_pipeline_config(config)
        key = (named.config.pipeline.kind, tuple(sorted(named.config.models.items())))
        if key not in self._pipelines:
            self._pipelines[key] = named.config.build()
        return self._pipelines[key]

    async def _deliver(self, job: RecipeParseJob) -> None:
        outcome = await deliver_webhook(self._session, job)
        try:
            await self._pg.set_recipe_webhook_outcome(
                job.id,
                status=outcome.status,
                attempts=outcome.attempts,
                error=outcome.error,
            )
        except Exception as error:
            self.log_error(
                "Storing the webhook outcome failed",
                error=describe_error(error),
            )

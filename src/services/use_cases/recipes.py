"""`RecipeService`: queue Instagram reel → `Recipe` jobs for `RecipeParseWorker` and read them
back. Parsing takes 30 s to minutes, so queuing only inserts a job and wakes the worker; the
result goes to the job's `callback_url` as a webhook."""

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import RecipeParseJob
from src.recipe_module.pipelines.configs import find_pipeline_config, load_pipeline_configs
from src.recipe_module.recipe_jobs import RecipeParseWorker
from src.services.errors import InvalidInputError, NotFoundError
from src.services.schemas import PipelineConfigInfo, RecipeParseAccepted
from src.utils.annotations import StrUUID
from src.utils.logs import LoggerMixin
from src.utils.order import get_log_id


class RecipeService(LoggerMixin):
    def __init__(self, pg_manager: PostgresManager, worker: RecipeParseWorker):
        self._pg = pg_manager
        self._worker = worker

    @staticmethod
    def list_configs() -> list[PipelineConfigInfo]:
        """Named pipelines from `pipeline-configs.yaml`; any name or keyword works as `config`."""
        return [
            PipelineConfigInfo(
                name=named.name,
                keywords=list(named.keywords),
                kind=named.config.pipeline.kind,
                components={role.value: model.value for role, model in named.config.models.items()},
            )
            for named in load_pipeline_configs()
        ]

    async def queue_parse(
            self,
            *,
            url: str,
            shortcode: str,
            config: str,
            callback_url: str,
            external_id: str | None,
            force_av: bool,
            force: bool,
    ) -> RecipeParseAccepted:
        """Insert a `PENDING` job under the resolved config name and wake the worker.

        `InvalidInputError` when `config` matches no config name or keyword.
        """
        try:
            named = find_pipeline_config(config)
        except KeyError as exc:
            raise InvalidInputError(
                f"Unknown config {config!r}; see GET /api/recipes/configs"
            ) from exc
        log_id = get_log_id()
        job = await self._pg.insert_recipe_parse(
            url=url,
            shortcode=shortcode,
            config=named.name,
            callback_url=callback_url,
            external_id=external_id,
            force_av=force_av,
            force=force,
            request_id=log_id,
        )
        self._worker.wake()
        self.log_info(
            "Recipe job queued",
            job_id=str(job.id),
            shortcode=job.shortcode,
            config=job.config,
            external_id=job.external_id,
        )
        return RecipeParseAccepted(
            job_id=str(job.id),
            status=job.status,
            config=job.config,
            log_id=log_id,
        )

    async def get_job(self, job_id: StrUUID) -> RecipeParseJob:
        """Job state, recipe and webhook outcome; `NotFoundError` when the id is unknown."""
        job = await self._pg.get_recipe_parse(job_id)
        if job is None:
            raise NotFoundError("Recipe job not found")
        return job

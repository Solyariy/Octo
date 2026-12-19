"""`/api/recipes`: Instagram reel → `Recipe`, for other services (`X-API-Key`, not user JWTs).

Parsing takes 30 s to minutes, so `POST /parse` only queues a job: `RecipeParseWorker` runs it
and POSTs a `RecipeWebhookPayload` to the job's `callback_url`. `GET /parse/{job_id}` is the
polling fallback for a lost webhook.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from starlette import status

from src.api.auth.api_key import ApiKeyDep
from src.api.dependencies import PostgresManagerDep, RecipeWorkerDep
from src.api.requests import RecipeParseRequest
from src.api.responses import PipelineConfigInfo
from src.db.postgres.schemas import RecipeParseJob
from src.recipe_parser.pipelines.configs import find_pipeline_config, load_pipeline_configs
from src.services.schemas import RecipeParseAccepted
from src.utils.logs import Logger
from src.utils.order import get_log_id

recipes_router = APIRouter(
    prefix="/api/recipes",
    tags=["recipes"],
    dependencies=[ApiKeyDep],
)


@recipes_router.get("/configs", response_model=list[PipelineConfigInfo])
async def list_configs() -> list[PipelineConfigInfo]:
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


@recipes_router.post(
    "/parse",
    response_model=RecipeParseAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def post_parse(
        body: RecipeParseRequest,
        pg_manager: PostgresManagerDep,
        worker: RecipeWorkerDep,
) -> RecipeParseAccepted:
    """Queue a parse; the result is POSTed to `callback_url` when the job ends."""
    try:
        named = find_pipeline_config(body.config)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown config {body.config!r}; see GET /api/recipes/configs",
        ) from exc
    log_id = get_log_id()
    job = await pg_manager.insert_recipe_parse(
        url=body.url,
        shortcode=body.shortcode,
        config=named.name,
        callback_url=str(body.callback_url),
        external_id=body.external_id,
        force_av=body.force_av,
        force=body.force,
        request_id=log_id,
    )
    worker.wake()
    Logger.info(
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


@recipes_router.get("/parse/{job_id}", response_model=RecipeParseJob)
async def get_parse(
        job_id: UUID,
        pg_manager: PostgresManagerDep,
) -> RecipeParseJob:
    """Job state, recipe and webhook delivery outcome."""
    job = await pg_manager.get_recipe_parse(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recipe job not found",
        )
    return job

"""`/api/recipes`: Instagram reel → `Recipe`, for other services (`X-API-Key`, not user JWTs).

Parsing takes 30 s to minutes, so `POST /parse` only queues a job: `RecipeParseWorker` runs it
and POSTs a `RecipeWebhookPayload` to the job's `callback_url`. `GET /parse/{job_id}` is the
polling fallback for a lost webhook. The logic lives in `src.services.use_cases.recipes.RecipeService`.
"""

from uuid import UUID

from fastapi import APIRouter
from starlette import status

from src.api.auth.api_key import ApiKeyDep
from src.api.dependencies import RecipeServiceDep
from src.api.requests import RecipeParseRequest
from src.db.postgres.schemas import RecipeParseJob
from src.services.schemas import PipelineConfigInfo, RecipeParseAccepted

recipes_router = APIRouter(
    prefix="/api/recipes",
    tags=["recipes"],
    dependencies=[ApiKeyDep],
)


@recipes_router.get("/configs", response_model=list[PipelineConfigInfo])
async def list_configs(service: RecipeServiceDep) -> list[PipelineConfigInfo]:
    """Named pipelines from `pipeline-configs.yaml`; any name or keyword works as `config`."""
    return service.list_configs()


@recipes_router.post(
    "/parse",
    response_model=RecipeParseAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def post_parse(
        body: RecipeParseRequest,
        service: RecipeServiceDep,
) -> RecipeParseAccepted:
    """Queue a parse; the result is POSTed to `callback_url` when the job ends."""
    return await service.queue_parse(
        url=body.url,
        shortcode=body.shortcode,
        config=body.config,
        callback_url=str(body.callback_url),
        external_id=body.external_id,
        force_av=body.force_av,
        force=body.force,
    )


@recipes_router.get("/parse/{job_id}", response_model=RecipeParseJob)
async def get_parse(
        job_id: UUID,
        service: RecipeServiceDep,
) -> RecipeParseJob:
    """Job state, recipe and webhook delivery outcome."""
    return await service.get_job(job_id)

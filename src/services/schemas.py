from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field, computed_field, field_validator

from src.db.postgres.schemas import Post
from src.db.qdrant.schemas import QdrantVector
from src.enums import Modality, Platform, ProcessingStatus
from src.link_scrapers.manager import LinkScraper
from src.recipe_parser.recipe.schemas import ParsePath, Recipe
from src.utils.annotations import StrUUID


class InputPost(BaseModel):
    """A post url to save; building one raises `ValidationError` when no scraper supports it."""

    url: str

    @field_validator("url")
    @classmethod
    def _supported_platform(cls, url: str) -> str:
        # UnsupportedLinkError is a ValueError, so FastAPI answers 422 naming the url.
        url = url.strip()
        LinkScraper.classify_platform(url)
        return url

    @computed_field
    @property
    def platform(self) -> Platform:
        return LinkScraper.classify_platform(self.url)


class SearchHit(BaseModel):
    """One post ranked by its best-matching point: the caption (`text`, `media_index` 0) or the
    media item at `media_index` in the post."""

    post: Post
    score: float
    modality: Modality
    media_index: int


class PipelineConfigInfo(BaseModel):
    """One named config from `pipeline-configs.yaml`, usable as `config` in a parse request."""

    name: str
    keywords: list[str]
    kind: str
    components: dict[str, str]


class PipelineStage(StrEnum):
    # Loading a link post (`LinkLoader`); `SAVE` puts its caption and media in lasting storage.
    # `TelegramLoader` does both in `DOWNLOAD`, file by file.
    SCRAPE = "scrape"
    DOWNLOAD = "download"
    SAVE = "save"
    # Every post (`OmniPipeline`); `STORE` upserts the vectors to Qdrant.
    EMBED = "embed"
    STORE = "store"
    FINALIZE = "finalize"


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


class ProcessingAccepted(BaseModel):
    """`POST /process/all` and retry response: grep the server log for `log_id` to trace the run.

    `task_id` is None when nothing was claimed.
    """

    log_id: StrUUID
    task_id: StrUUID | None = None
    post_ids: list[StrUUID]


class UploadState(StrEnum):
    STARTED = "started"
    # Sent before; nothing was started.
    ALREADY_SAVED = "already_saved"
    IN_PROCESS = "in_process"
    FAILED_BEFORE = "failed_before"


class UploadResult(BaseModel):
    post_id: UUID
    state: UploadState


class RecipeParseAccepted(BaseModel):
    """`POST /api/recipes/parse` response; the result arrives later on the job's `callback_url`."""

    job_id: StrUUID
    status: ProcessingStatus
    config: str
    log_id: StrUUID


class RecipeWebhookPayload(BaseModel):
    """JSON body POSTed to a recipe job's `callback_url` once the job ends.

    `status` is `success` (with `recipe`) or `failed` (with `error`). `parse_seconds` sums the
    pipeline's stage times (model swap time excluded); a `reused` job carries the original job's
    recipe, models and times.
    """

    job_id: StrUUID
    external_id: str | None
    url: str
    shortcode: str
    config: str
    status: ProcessingStatus
    recipe: Recipe | None
    error: str | None
    path: ParsePath | None
    reused: bool
    models: dict[str, str]
    stage_seconds: dict[str, float]
    parse_seconds: float

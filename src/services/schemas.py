from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field, computed_field, field_validator

from src.db.postgres.schemas import Post
from src.enums import Modality, Platform, ProcessingStatus
from src.link_scrapers.manager import LinkScraper
from src.link_scrapers.schemas import ScrapedPost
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
    """One post ranked by its best-matching point (caption, image or video)."""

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
    SCRAPE = "scrape"
    DOWNLOAD = "download"
    EMBED = "embed"
    STORE = "store"
    FINALIZE = "finalize"


class EmbeddingItem(BaseModel):
    """One thing to embed: the post caption (text) or a downloaded image/video (local path)."""

    post_id: UUID
    platform: Platform
    modality: Modality
    media_index: int
    content: str


class PostJob(BaseModel):
    """Per-post pipeline state; a job stops at its first failed stage."""

    post: Post
    scraped: ScrapedPost | None = None
    items: list[EmbeddingItem] = Field(default_factory=list)
    failed_stage: PipelineStage | None = None
    error: str | None = None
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

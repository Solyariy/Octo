from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

from src.enums import Modality, Platform, ProcessingStatus, StorageBackend, WebhookStatus
from src.recipe_parser.recipe.schemas import ParseResult, Recipe


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: UUID
    email: str
    tg_id: int | None = None
    username: str | None = None


class PostIdUrl(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    url: str


class Post(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    url: str
    platform: Platform
    status: ProcessingStatus
    text: str | None = None
    loaded_at: datetime | None = None
    created_at: datetime


class Task(BaseModel):
    """A processing batch; `status` is derived from the counts, never stored."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_id: str
    user_id: UUID
    created_at: datetime
    total_count: int
    success_count: int
    failed_count: int

    @computed_field
    @property
    def status(self) -> ProcessingStatus:
        if self.success_count + self.failed_count < self.total_count:
            return ProcessingStatus.IN_PROCESS
        if self.failed_count:
            return ProcessingStatus.FAILED
        return ProcessingStatus.SUCCESS


class TaskPost(BaseModel):
    """A post plus its outcome in one task (`stage`/`error` set only when it failed there)."""

    post: Post
    status: ProcessingStatus
    stage: str | None
    error: str | None


class TaskDetail(Task):
    posts: list[TaskPost]


class InterruptedTask(BaseModel):
    """A task a stopped process left unfinished, with everything needed to run it again."""

    id: UUID
    request_id: str
    resume_count: int
    user: UserInfo
    posts: list[Post]


class ScraperStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    platform: Platform
    last_request_status: ProcessingStatus
    updated_at: datetime


class MediaFile(BaseModel):
    """A `media_files` row: one stored image or video of a post."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    post_id: UUID
    media_index: int
    modality: Modality
    storage: StorageBackend
    storage_key: str
    mime_type: str | None
    size_bytes: int
    width: int | None
    height: int | None
    duration_s: float | None
    thumb_key: str | None
    telegram_file_unique_id: str | None
    created_at: datetime


class RecipeParseJob(BaseModel):
    """A `recipe_parses` row. `result` (the full `ParseResult`) is internal: never serialized."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    url: str
    shortcode: str
    config: str
    force_av: bool
    force: bool
    callback_url: str
    external_id: str | None
    status: ProcessingStatus
    recipe: Recipe | None
    error: str | None
    reused_from: UUID | None
    webhook_status: WebhookStatus
    webhook_attempts: int
    webhook_error: str | None
    request_id: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result: ParseResult | None = Field(default=None, exclude=True)

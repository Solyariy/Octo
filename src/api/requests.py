"""HTTP-only request bodies. Domain inputs shared with other entry points (`InputPost`) live in
`src.services.schemas`; what the API sends back is in `responses.py`."""

from pydantic import AnyHttpUrl, BaseModel, Field, computed_field, field_validator

from src.enums import Platform
from src.link_scrapers.manager import LinkScraper
from src.link_scrapers.scrapers.instagram_common import extract_shortcode


class RecipeParseRequest(BaseModel):
    """`POST /api/recipes/parse`: parse one Instagram reel and POST the result to `callback_url`."""

    url: str = Field(description="Instagram reel or post url")
    callback_url: AnyHttpUrl = Field(
        description="Receives the `RecipeWebhookPayload` POST",
    )
    config: str = Field(
        default="base",
        description="`pipeline-configs.yaml` config name or keyword (see GET /api/recipes/configs)",
    )
    force_av: bool = Field(
        default=False,
        description="Run the audio/video stages even when the caption alone gives a recipe",
    )
    force: bool = Field(
        default=False,
        description="Parse again even if this reel was parsed before with the same config",
    )
    external_id: str | None = Field(
        default=None,
        max_length=255,
        description="Caller's own id, echoed back in the webhook",
    )

    @field_validator("url")
    @classmethod
    def _instagram_only(cls, url: str) -> str:
        url = url.strip()
        if LinkScraper.classify_platform(url) is not Platform.INSTAGRAM:
            raise ValueError("only Instagram reels are supported")
        return url

    @computed_field
    @property
    def shortcode(self) -> str:
        return extract_shortcode(self.url)

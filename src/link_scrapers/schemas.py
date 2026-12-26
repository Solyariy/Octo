from pydantic import BaseModel, Field

from src.enums import Modality, Platform
from src.link_scrapers.scrapers.instagram_common import ReelData
from src.link_scrapers.scrapers.threads import ThreadsPost


class ScrapedMedia(BaseModel):
    modality: Modality
    url: str


class ScrapedPost(BaseModel):
    """A scraped post, whatever the platform; `media` keeps the post's own order."""

    media: list[ScrapedMedia] = Field(default_factory=list)
    text: str | None = None
    platform: Platform

    @classmethod
    def from_scraper(cls, data: ReelData | ThreadsPost) -> "ScrapedPost":
        match data:
            case ReelData():
                return cls._from_instagram_reel(data)
            case ThreadsPost():
                return cls._from_threads_post(data)
            case _:
                raise TypeError(f"Unsupported scraper result {type(data).__name__}")

    @classmethod
    def _from_instagram_reel(cls, data: ReelData) -> "ScrapedPost":
        if data.carousel:
            media = [ScrapedMedia(modality=m.modality, url=m.url) for m in data.carousel]
        elif data.video_url:
            media = [ScrapedMedia(modality=Modality.VIDEO, url=data.video_url)]
        elif data.thumbnail_url:
            # A reel's thumbnail is only a preview; it counts as content for photo posts alone.
            media = [ScrapedMedia(modality=Modality.IMAGE, url=data.thumbnail_url)]
        else:
            media = []
        return cls(
            media=media,
            text=data.caption,
            platform=Platform.INSTAGRAM,
        )

    @classmethod
    def _from_threads_post(cls, data: ThreadsPost) -> "ScrapedPost":
        return cls(
            media=[ScrapedMedia(modality=Modality(m.kind), url=m.url) for m in data.media],
            text=data.text or None,
            platform=Platform.THREADS,
        )

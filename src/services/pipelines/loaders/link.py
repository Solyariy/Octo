"""`LinkLoader`: put a link post's caption and media into lasting storage.

Scrape -> download into scratch -> save through `MediaService`, then set `posts.loaded_at`.
All or nothing per post: one failed file fails the post and leaves nothing stored.
"""

import asyncio
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

import aiofiles.tempfile
import aiohttp

from src.db.postgres.manager import PostgresManager
from src.enums import Modality
from src.link_scrapers.manager import LinkScraper
from src.link_scrapers.schemas import ScrapedMedia, ScrapedPost
from src.services.pipelines.stages import PipelineStages, PostJob
from src.services.schemas import PipelineStage
from src.services.use_cases.media import MediaService
from src.settings import main_settings
from src.utils.basic import download_and_save_file
from src.utils.media import with_real_image_suffix

_KNOWN_SUFFIXES = {
    Modality.IMAGE: ({".jpg", ".jpeg", ".png", ".webp", ".heic"}, ".jpg"),
    Modality.VIDEO: ({".mp4", ".mov", ".webm", ".mkv"}, ".mp4"),
}


def _media_suffix(media: ScrapedMedia) -> str:
    known, default = _KNOWN_SUFFIXES[media.modality]
    suffix = Path(urlparse(media.url).path).suffix.lower()
    return suffix if suffix in known else default


class LinkLoader(PipelineStages):
    def __init__(
            self,
            pg_manager: PostgresManager,
            aiohttp_client: aiohttp.ClientSession,
            media: MediaService,
    ):
        self._pg = pg_manager
        self._aiohttp_client = aiohttp_client
        self._media = media
        self._link_scraper = LinkScraper(aiohttp_client, pg_manager)

    async def load(self, jobs: list[PostJob]) -> None:
        """Load every active job; each ends failed, or with a `job.post` that has `loaded_at`."""
        scraped: dict[UUID, ScrapedPost] = {}
        async with self._stage(PipelineStage.SCRAPE, jobs):
            scraped = await self._scrape(jobs)

        main_settings.TEMP_DIR_PATH.mkdir(parents=True, exist_ok=True)
        async with aiofiles.tempfile.TemporaryDirectory(
            dir=main_settings.TEMP_DIR_PATH,
            prefix="omni_",
        ) as temp_dir:
            files: dict[UUID, list[Path]] = {}
            async with self._stage(PipelineStage.DOWNLOAD, jobs):
                files = await self._download(
                    jobs,
                    scraped,
                    Path(temp_dir),
                )
            async with self._stage(PipelineStage.SAVE, jobs):
                for job in self._active(jobs):
                    await self._save(
                        job,
                        scraped[job.post.id],
                        files[job.post.id],
                    )

    async def _scrape(self, jobs: list[PostJob]) -> dict[UUID, ScrapedPost]:
        active = self._active(jobs)
        results = await self._link_scraper.scrap_bulk([job.post.url for job in active])
        scraped = {}
        for job, result in zip(
            active,
            results,
            strict=True,
        ):
            if isinstance(result, BaseException):
                self._fail(
                    job,
                    PipelineStage.SCRAPE,
                    result,
                )
                continue
            if not (result.text or result.media):
                self._fail(
                    job,
                    PipelineStage.SCRAPE,
                    "empty_post: no text, images or videos",
                )
                continue
            scraped[job.post.id] = result
            self.log_info(
                "Post scraped",
                post_id=str(job.post.id),
                platform=job.post.platform,
                has_text=bool(result.text),
                media=[str(m.modality) for m in result.media],
            )
        return scraped

    async def _download(
            self,
            jobs: list[PostJob],
            scraped: dict[UUID, ScrapedPost],
            temp_dir: Path,
    ) -> dict[UUID, list[Path]]:
        """Each active job's files in post order; one failed download fails its post."""
        targets: list[tuple[PostJob, ScrapedMedia, Path]] = []
        for job in self._active(jobs):
            for index, media in enumerate(scraped[job.post.id].media):
                name = f"{job.post.id}_{index:02d}{_media_suffix(media)}"
                targets.append((job, media, temp_dir / name))

        results = await asyncio.gather(
            *[
                download_and_save_file(
                    url=media.url,
                    destination=destination,
                    aiohttp_client=self._aiohttp_client,
                )
                for _, media, destination in targets
            ],
            return_exceptions=True,
        )

        files: dict[UUID, list[Path]] = {job.post.id: [] for job in self._active(jobs)}
        for (job, media, destination), result in zip(
            targets,
            results,
            strict=True,
        ):
            if not isinstance(result, BaseException):
                files[job.post.id].append(destination)
            elif job.is_active:
                self._fail(
                    job,
                    PipelineStage.DOWNLOAD,
                    result,
                    media_url=media.url,
                    modality=media.modality,
                )
        for job in self._active(jobs):
            self.log_info(
                "Post media downloaded",
                post_id=str(job.post.id),
                files=len(files[job.post.id]),
                bytes=sum(path.stat().st_size for path in files[job.post.id]),
            )
        return files

    async def _save(
            self,
            job: PostJob,
            scraped: ScrapedPost,
            files: list[Path],
    ) -> None:
        post_id = job.post.id
        try:
            # A run cut off here may have stored items the post no longer has.
            await self._media.delete_for_post(post_id)
            for index, (media, path) in enumerate(
                zip(
                    scraped.media,
                    files,
                    strict=True,
                )
            ):
                if media.modality == Modality.IMAGE:
                    path = await asyncio.to_thread(with_real_image_suffix, path)
                await self._media.store(
                    job.post,
                    media.modality,
                    index,
                    path,
                )
            job.post = await self._pg.mark_post_loaded(post_id, scraped.text)
        except Exception as e:
            self._fail(
                job,
                PipelineStage.SAVE,
                e,
            )
            try:
                await self._media.delete_for_post(post_id)
            except Exception as cleanup_error:
                self.log_error(
                    "Could not remove a failed post's media; the next load does",
                    error=cleanup_error,
                    post_id=str(post_id),
                )

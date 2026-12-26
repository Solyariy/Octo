"""`TelegramLoader`: put the files of a post sent to the bot into lasting storage.

Files fail one by one: the others are stored and embedded, the post ends `FAILED`, and a retry
fetches only what is missing. A file's error is kept in `posts.source_data` for the bot to show.
"""

import asyncio

from aiogram import Bot

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import Post, TelegramFile
from src.enums import Modality
from src.services.pipelines.stages import PipelineStages, PostJob
from src.services.runtime.telegram_client import fetch_telegram_file, without_token
from src.services.schemas import PipelineStage
from src.services.use_cases.media import MediaService
from src.utils.basic import describe_error
from src.utils.media import probe_image, probe_video


class UnreadableFileError(Exception):
    """The file arrived but is not an image or video we can open; a retry cannot help."""


class TelegramLoader(PipelineStages):
    def __init__(
            self,
            pg_manager: PostgresManager,
            bot: Bot | None,
            media: MediaService,
    ):
        self._pg = pg_manager
        self._bot = bot
        self._media = media

    async def load(self, jobs: list[PostJob]) -> None:
        """Load every active job; each ends failed, `incomplete`, or with `loaded_at` set."""
        async with self._stage(PipelineStage.DOWNLOAD, jobs):
            if self._bot is None:
                raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
            await asyncio.gather(*[self._load_post(job) for job in self._active(jobs)])

    async def _load_post(self, job: PostJob) -> None:
        post = job.post
        try:
            source = post.source_data
            stored = {row.media_index for row in await self._media.list_for_post(post.id)}
            missing = [i for i in range(len(source.files)) if i not in stored]
            errors = await asyncio.gather(
                *[
                    self._load_file(
                        post,
                        index,
                        source.files[index],
                    )
                    for index in missing
                ]
            )
            for index, error in zip(
                missing,
                errors,
                strict=True,
            ):
                source.files[index].error = error
            await self._pg.set_post_source(post.id, source)
            failed = [index for index in missing if source.files[index].error]
            if not failed:
                job.post = await self._pg.mark_post_loaded(post.id, post.text)
                return
            total = len(source.files)
            summary = f"{total - len(failed)} of {total} files saved; " + "; ".join(
                f"file {index + 1}: {source.files[index].error}" for index in failed
            )
            if len(failed) == total:
                self._fail(
                    job,
                    PipelineStage.DOWNLOAD,
                    summary,
                )
            else:
                job.incomplete = summary
        except Exception as e:
            self._fail(
                job,
                PipelineStage.DOWNLOAD,
                e,
            )

    async def _load_file(
            self,
            post: Post,
            index: int,
            file: TelegramFile,
    ) -> str | None:
        """Fetch and store one file; returns the reason when that failed."""
        try:
            path = await fetch_telegram_file(self._bot, file.file_id)
            probe = probe_image if file.modality == Modality.IMAGE else probe_video
            try:
                await asyncio.to_thread(probe, path)
            except Exception as e:
                raise UnreadableFileError(f"{type(e).__name__}: {e}") from e
            await self._media.store(
                post,
                file.modality,
                index,
                path,
                mime_type=file.mime_type,
                telegram_file_unique_id=file.file_unique_id,
                remove_source=True,
            )
        except Exception as e:
            reason = without_token(self._bot, describe_error(e))
            self.log_warning(
                "Telegram file not stored",
                post_id=str(post.id),
                media_index=index,
                reason=reason,
            )
            return reason
        return None

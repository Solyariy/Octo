"""`UploadService`: what the Telegram bot does with a message: save its files or link as a post,
start processing it, retry it. The outcome arrives through `PostService.on_task_finished`."""

import asyncio
import hashlib
from uuid import UUID

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import Post, TelegramSource, UserInfo
from src.enums import Platform, ProcessingStatus
from src.services.errors import ConflictError, InvalidInputError, NotFoundError
from src.services.schemas import InputPost, UploadResult, UploadState
from src.services.use_cases.posts import POST_NOT_FOUND, PostService
from src.utils.logs import LoggerMixin

# How often a late album item checks whether its album is still being processed.
_BUSY_WAIT_S = 2.0

_STATES = {
    ProcessingStatus.SUCCESS: UploadState.ALREADY_SAVED,
    ProcessingStatus.IN_PROCESS: UploadState.IN_PROCESS,
    ProcessingStatus.FAILED: UploadState.FAILED_BEFORE,
}


def upload_url(source: TelegramSource) -> str:
    """The same files give the same url in any order, so sending them again is a duplicate."""
    ids = sorted(file.file_unique_id for file in source.files)
    if len(ids) == 1:
        return f"telegram://{ids[0]}"
    digest = hashlib.sha256("\n".join(ids).encode()).hexdigest()[:32]
    return f"telegram://album/{digest}"


class UploadService(LoggerMixin):
    def __init__(self, pg_manager: PostgresManager, posts: PostService):
        self._pg = pg_manager
        self._posts = posts

    async def submit_files(
            self,
            user: UserInfo,
            source: TelegramSource,
            text: str | None,
            media_group_id: str | None,
    ) -> UploadResult:
        """Save the files as one post and start processing it.

        Files of an album that already has a post join that post, once it is not being processed.
        """
        if not source.files:
            raise InvalidInputError("There are no files to save")
        album = None
        if media_group_id is not None:
            album = await self._pg.get_post_by_media_group(user.id, media_group_id)
        if album is not None:
            known = {file.file_unique_id for file in album.source_data.files}
            if any(file.file_unique_id not in known for file in source.files):
                return await self._join_album(
                    user,
                    album,
                    source,
                    text,
                )
        return await self._submit(
            user,
            url=album.url if album else upload_url(source),
            platform=Platform.TELEGRAM,
            text=text,
            source=source,
            media_group_id=media_group_id,
        )

    async def submit_link(
            self,
            user: UserInfo,
            link: InputPost,
            source: TelegramSource,
    ) -> UploadResult:
        """Save a link sent to the bot like `POST /save` does, and start processing it."""
        return await self._submit(
            user,
            url=link.url,
            platform=link.platform,
            text=None,
            source=source,
            media_group_id=None,
        )

    async def retry(
            self,
            user: UserInfo,
            post_id: UUID,
            chat_id: int,
            status_message_id: int,
    ) -> None:
        """Process a `FAILED` post again, reporting to the given message; `ConflictError` when it
        is not failed (any more)."""
        post = await self._posts.get(user, post_id)
        if post.status != ProcessingStatus.FAILED:
            raise ConflictError("This was already retried")
        await self._report_to(
            post,
            chat_id,
            status_message_id,
        )
        if not await self._posts.process(
            user,
            post.id,
            ProcessingStatus.FAILED,
        ):
            raise ConflictError("This was already retried")

    async def _submit(
            self,
            user: UserInfo,
            *,
            url: str,
            platform: Platform,
            text: str | None,
            source: TelegramSource,
            media_group_id: str | None,
    ) -> UploadResult:
        post = await self._pg.insert_post(
            user_id=user.id,
            url=url,
            platform=platform,
            text=text,
            source=source,
            media_group_id=media_group_id,
        )
        if post is None:
            post = await self._pg.get_post_by_url(user.id, url)
            if post is None:
                raise NotFoundError(POST_NOT_FOUND)
            if post.status != ProcessingStatus.PENDING:
                return UploadResult(post_id=post.id, state=_STATES[post.status])
            # Saved but never started (`POST /save`, or a stop in between): start it now.
            await self._report_to(
                post,
                source.chat_id,
                source.status_message_id,
            )
        self.log_info(
            "Upload saved",
            user_id=str(user.id),
            post_id=str(post.id),
            platform=platform,
            files=len(source.files),
            media_group_id=media_group_id,
        )
        return await self._start(user, post.id)

    async def _join_album(
            self,
            user: UserInfo,
            album: Post,
            source: TelegramSource,
            text: str | None,
    ) -> UploadResult:
        while (
            post := await self._pg.append_post_files(
                album.id,
                source,
                text,
            )
        ) is None:
            await asyncio.sleep(_BUSY_WAIT_S)
        self.log_info(
            "Files joined their album",
            user_id=str(user.id),
            post_id=str(post.id),
            files=len(post.source_data.files),
        )
        return await self._start(user, post.id)

    async def _start(self, user: UserInfo, post_id: UUID) -> UploadResult:
        started = await self._posts.process(
            user,
            post_id,
            ProcessingStatus.PENDING,
        )
        return UploadResult(
            post_id=post_id,
            state=UploadState.STARTED if started else UploadState.IN_PROCESS,
        )

    async def _report_to(
            self,
            post: Post,
            chat_id: int,
            status_message_id: int | None,
    ) -> None:
        source = post.source_data or TelegramSource(chat_id=chat_id)
        source.chat_id = chat_id
        source.status_message_id = status_message_id
        await self._pg.set_post_source(post.id, source)

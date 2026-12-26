"""What the bot does with a message. Each handler makes one `UploadService` call per post."""

from collections.abc import Awaitable
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message
from pydantic import ValidationError

from src.db.postgres.schemas import TelegramSource, UserInfo
from src.enums import ProcessingStatus
from src.services.container import OctoServices
from src.services.errors import ConflictError
from src.services.schemas import InputPost, UploadResult, UploadState
from src.telegram import texts
from src.telegram.albums import AlbumCollector
from src.telegram.keyboards import RetryPost, retry_keyboard
from src.telegram.messages import find_links, telegram_file
from src.utils.logs import Logger


def build_router() -> Router:
    """A new router each time: aiogram attaches one to a single dispatcher only."""
    router = Router(name="octo")
    router.message.register(on_start, CommandStart())
    router.message.register(on_media, F.photo | F.video | F.document)
    router.message.register(on_text, F.text)
    router.message.register(on_other)
    router.callback_query.register(on_retry, RetryPost.filter())
    return router


async def on_start(message: Message) -> None:
    await message.answer(texts.HELP)


async def on_other(message: Message) -> None:
    await message.answer(texts.UNSUPPORTED)


async def on_media(
        message: Message,
        user: UserInfo,
        services: OctoServices,
        albums: AlbumCollector,
) -> None:
    batch = [message]
    if message.media_group_id is not None:
        batch = await albums.collect(message)
        if batch is None:
            return  # a later item of the album handles it

    files = []
    for item in batch:
        file = telegram_file(item)
        if file is None:
            await item.reply(texts.UNSUPPORTED_FILE)
        else:
            files.append(file)
    if not files:
        return

    status = await batch[0].reply(texts.saving(len(files)))
    source = TelegramSource(
        chat_id=message.chat.id,
        status_message_id=status.message_id,
        files=files,
    )
    await _submit(
        status,
        services.uploads.submit_files(
            user,
            source,
            text="\n".join(item.caption for item in batch if item.caption) or None,
            media_group_id=message.media_group_id,
        ),
    )


async def on_text(
        message: Message,
        user: UserInfo,
        services: OctoServices,
) -> None:
    links = find_links(message.text)
    if not links:
        await message.answer(texts.HELP)
        return
    for url in links:
        try:
            link = InputPost(url=url)
        except ValidationError:
            await message.reply(texts.UNSUPPORTED_LINK)
            continue
        status = await message.reply(texts.saving(1))
        source = TelegramSource(
            chat_id=message.chat.id,
            status_message_id=status.message_id,
        )
        await _submit(
            status,
            services.uploads.submit_link(
                user,
                link,
                source,
            ),
        )


async def on_retry(
        callback: CallbackQuery,
        callback_data: RetryPost,
        user: UserInfo,
        services: OctoServices,
        bot: Bot,
) -> None:
    post = await services.posts.get(user, callback_data.post_id)
    if post.status != ProcessingStatus.FAILED:
        await callback.answer(texts.ALREADY_RETRIED)
        return
    await callback.answer()
    # Before the retry starts, so that this never replaces its outcome.
    if isinstance(callback.message, Message):
        status = callback.message
        await status.edit_text(texts.RETRYING)
    else:  # too old for Telegram to show it to the bot
        status = await bot.send_message(callback.message.chat.id, texts.RETRYING)
    # A second tap: the first one's outcome will be shown.
    with suppress(ConflictError):
        await services.uploads.retry(
            user,
            callback_data.post_id,
            chat_id=status.chat.id,
            status_message_id=status.message_id,
        )


async def _submit(status: Message, upload: Awaitable[UploadResult]) -> None:
    """Run the upload; edit `status` when nothing was started, or leave it to the reporter."""
    try:
        result = await upload
    except Exception as e:
        Logger.error("Upload failed", error=e)
        await status.edit_text(texts.UNEXPECTED_ERROR)
        return
    if result.state == UploadState.STARTED:
        return
    failed = result.state == UploadState.FAILED_BEFORE
    await status.edit_text(
        texts.STATES[result.state],
        reply_markup=retry_keyboard(result.post_id) if failed else None,
    )

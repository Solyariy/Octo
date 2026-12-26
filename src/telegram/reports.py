"""`OutcomeReporter`: show the sender how saving a post ended."""

from uuid import UUID

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, ReplyParameters

from src.db.postgres.schemas import TaskPost, TelegramSource, UserInfo
from src.enums import ProcessingStatus
from src.services.use_cases.tasks import TaskService
from src.telegram import texts
from src.telegram.keyboards import retry_keyboard
from src.utils.logs import LoggerMixin


class OutcomeReporter(LoggerMixin):
    def __init__(self, bot: Bot, tasks: TaskService):
        self._bot = bot
        self._tasks = tasks

    async def report(self, user: UserInfo, task_id: UUID) -> None:
        """Report every post of a finished task that came from the bot."""
        task = await self._tasks.get_detail(user, str(task_id))
        for item in task.posts:
            if item.post.source_data is None or item.status == ProcessingStatus.IN_PROCESS:
                continue
            try:
                await self._report_post(item)
            except TelegramAPIError as e:
                self.log_warning(
                    "Could not report a post's outcome",
                    error=e,
                    post_id=str(item.post.id),
                )

    async def _report_post(self, item: TaskPost) -> None:
        source = item.post.source_data
        failed = [file for file in source.files if file.error is not None]
        retry = item.status == ProcessingStatus.FAILED and not (
            failed and all(texts.is_unreadable(file) for file in failed)
        )
        await self._show_status(
            source,
            texts.outcome(item),
            retry_keyboard(item.post.id) if retry else None,
        )
        if len(source.files) == 1:
            return  # the status message already says why
        for file in failed:
            await self._bot.send_message(
                source.chat_id,
                texts.file_error(file),
                reply_parameters=ReplyParameters(
                    message_id=file.message_id,
                    allow_sending_without_reply=True,
                ),
            )

    async def _show_status(
            self,
            source: TelegramSource,
            text: str,
            keyboard: InlineKeyboardMarkup | None,
    ) -> None:
        """Edit the status message; send a new one when it is gone."""
        if source.status_message_id is not None:
            try:
                await self._bot.edit_message_text(
                    text,
                    chat_id=source.chat_id,
                    message_id=source.status_message_id,
                    reply_markup=keyboard,
                )
            except TelegramBadRequest as e:
                if "not modified" in e.message:
                    return
            else:
                return
        await self._bot.send_message(
            source.chat_id,
            text,
            reply_markup=keyboard,
        )

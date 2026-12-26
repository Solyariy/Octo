"""`LinkedUserMiddleware`: who may use the bot, one `log_id` per update, and error replies."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message

from src.services.errors import ServiceError, UnauthorizedError
from src.services.use_cases.users import UserService
from src.settings import LOG_ID
from src.telegram import texts
from src.utils.logs import LoggerMixin
from src.utils.order import get_uuid_str


class LinkedUserMiddleware(LoggerMixin, BaseMiddleware):
    """Passes `user` (`UserInfo`) to handlers; anyone not linked, and any group, is ignored."""

    def __init__(self, users: UserService):
        self._users = users

    async def __call__(
            self,
            handler: Callable[[Message | CallbackQuery, dict[str, Any]], Awaitable[Any]],
            event: Message | CallbackQuery,
            data: dict[str, Any],
    ) -> Any:
        # aiogram runs each update in its own task, so this reaches only this update's work.
        LOG_ID.set(get_uuid_str())
        message = event if isinstance(event, Message) else event.message
        sender = event.from_user
        if sender is None or message is None or message.chat.type != ChatType.PRIVATE:
            return None
        try:
            data["user"] = await self._users.by_tg_id(sender.id)
        except UnauthorizedError:
            self.log_info(
                "Ignored a Telegram account that is not linked",
                tg_id=sender.id,
                username=sender.username,
            )
            return None
        try:
            return await handler(event, data)
        except ServiceError as e:
            await event.answer(e.message)
        except Exception as e:
            self.log_error("Telegram update failed", error=e)
            await event.answer(texts.UNEXPECTED_ERROR)
        return None

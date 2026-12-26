"""`OctoBot`: the Telegram entry point, polling inside the FastAPI process.

Handlers save a post and return; the outcome is shown later by `OutcomeReporter`, which hears
about every finished task, resumed and retried ones included.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from aiogram import Dispatcher
from aiogram.exceptions import TelegramUnauthorizedError

from src.services.container import OctoServices
from src.settings import main_settings
from src.telegram.albums import AlbumCollector
from src.telegram.handlers import build_router
from src.telegram.middleware import LinkedUserMiddleware
from src.telegram.reports import OutcomeReporter
from src.utils.logs import LoggerMixin

# aiogram repeats failed polls itself, but not its first `getMe` (e.g. the server is still down).
_START_RETRY_S = 10
# How long shutdown waits for handlers, e.g. an album still being collected.
_HANDLERS_DRAIN_S = 10


class OctoBot(LoggerMixin):
    """Does nothing when `services.bot` is None (no token)."""

    def __init__(self, services: OctoServices):
        self._services = services
        self._bot = services.bot
        if self._bot is not None:
            services.posts.on_task_finished(
                OutcomeReporter(self._bot, services.tasks).report,
            )

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        if self._bot is None:
            self.log_info("Telegram bot is off: TELEGRAM_BOT_TOKEN is not set")
            yield
            return
        dispatcher = self._build_dispatcher()
        polling = asyncio.create_task(self._poll(dispatcher), name="telegram-polling")
        try:
            yield
        finally:
            try:
                await dispatcher.stop_polling()
            except RuntimeError:
                # Not polling now: waiting to try again, or given up.
                polling.cancel()
            with suppress(asyncio.CancelledError):
                await polling

    def _build_dispatcher(self) -> Dispatcher:
        dispatcher = Dispatcher(services=self._services, albums=AlbumCollector())
        middleware = LinkedUserMiddleware(self._services.users)
        dispatcher.message.outer_middleware(middleware)
        dispatcher.callback_query.outer_middleware(middleware)
        dispatcher.include_router(build_router())
        return dispatcher

    async def _poll(self, dispatcher: Dispatcher) -> None:
        while True:
            self.log_info(
                "Telegram polling starts",
                api_url=main_settings.TELEGRAM_API_URL,
            )
            try:
                await dispatcher.start_polling(
                    self._bot,
                    handle_signals=False,  # uvicorn handles them
                    close_bot_session=False,  # `services_lifespan` owns the client
                    tasks_shutdown_timeout=_HANDLERS_DRAIN_S,
                )
            except TelegramUnauthorizedError as e:
                self.log_error(
                    "Telegram rejected the bot token; the bot stays off",
                    error=e,
                )
                return
            except Exception as e:
                self.log_warning(
                    "Telegram polling failed; trying again",
                    error=e,
                    wait_s=_START_RETRY_S,
                )
                await asyncio.sleep(_START_RETRY_S)
            else:
                return

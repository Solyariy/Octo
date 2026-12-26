"""The Telegram `Bot` client, always on the local Bot API server (`TELEGRAM_API_URL`)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import SimpleFilesPathWrapper, TelegramAPIServer

from src.settings import main_settings

# Where the server keeps a bot's files, in its own container; the folder is named after the token.
_SERVER_ROOT = Path("/var/lib/telegram-bot-api")
# In `--local` mode getFile answers only once the server has the whole file. After a timeout the
# server goes on downloading, so a later attempt continues where this one stopped.
GET_FILE_TIMEOUT_S = 600
# For a moment after a stored file was removed, getFile still returns its old path.
_STALE_PATH_ATTEMPTS = 5
_STALE_PATH_WAIT_S = 2.0


@asynccontextmanager
async def telegram_bot_lifespan() -> AsyncIterator[Bot | None]:
    """App-scoped client; None without `TELEGRAM_BOT_TOKEN`. Opens no connection by itself."""
    if main_settings.TELEGRAM_BOT_TOKEN is None:
        yield None
        return
    token = main_settings.TELEGRAM_BOT_TOKEN.get_secret_value()
    api = TelegramAPIServer.from_base(
        main_settings.TELEGRAM_API_URL,
        is_local=True,
        wrap_local_file=SimpleFilesPathWrapper(
            server_path=_SERVER_ROOT / token,
            local_path=main_settings.TELEGRAM_FILES_PATH,
        ),
    )
    async with Bot(token=token, session=AiohttpSession(api=api)) as bot:
        yield bot


async def fetch_telegram_file(bot: Bot, file_id: str) -> Path:
    """Have the server download the file; returns its path under `TELEGRAM_FILES_PATH`."""
    for attempt in range(_STALE_PATH_ATTEMPTS):
        if attempt:
            await asyncio.sleep(_STALE_PATH_WAIT_S)
        file = await bot.get_file(file_id, request_timeout=GET_FILE_TIMEOUT_S)
        path = Path(bot.session.api.wrap_local_file.to_local(file.file_path))
        if path.is_file():
            return path
    raise FileNotFoundError("the Bot API server returned a path with no file")


def without_token(bot: Bot, text: str) -> str:
    """`text` safe to log or store: raw server paths contain the token."""
    return text.replace(bot.token, "<token>")

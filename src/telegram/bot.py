"""Demo Telegram bot: checks that uploads travel Telegram -> local Bot API server -> this disk.

Run with `uv run python -m src.telegram.bot` while the compose `telegram-bot-api` service is up. It stores
nothing in Octo: received files stay in `TELEGRAM_FILES_PATH`.
"""

import asyncio
import time
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import SimpleFilesPathWrapper, TelegramAPIServer
from aiogram.filters import CommandStart
from aiogram.types import Message

from src.settings import main_settings
from src.utils.logs import Logger

# Demo allowlist; the real bot looks users up with `UserService.by_tg_id`.
# In `--local` mode getFile answers only once the server has downloaded the whole file.
GET_FILE_TIMEOUT_S = 600

if main_settings.TELEGRAM_BOT_TOKEN is None:
    raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in .env")

token = main_settings.TELEGRAM_BOT_TOKEN.get_secret_value()
api = TelegramAPIServer.from_base(
    main_settings.TELEGRAM_API_URL,
    is_local=True,
    wrap_local_file=SimpleFilesPathWrapper(
        server_path=Path("/var/lib/telegram-bot-api") / token,
        local_path=main_settings.TELEGRAM_FILES_PATH,
    ),
)

dp = Dispatcher()
# Messages from anyone else match no handler, so they are ignored silently.
dp.message.filter(F.from_user.id.in_(ALLOWED_TG_IDS))


@dp.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        f"Hello, {message.from_user.full_name}!\n"
        "Send me a photo or a video. To keep the original quality, send it as a file."
    )


@dp.message(F.photo | F.video | F.document)
async def on_media(message: Message, bot: Bot) -> None:
    # Telegram offers a photo in several sizes; the last one is the largest.
    media = message.document or message.video or message.photo[-1]
    mime_type = "image/jpeg" if message.photo else (media.mime_type or "unknown")
    if message.document and not mime_type.startswith(("image/", "video/")):
        await message.reply(
            f"Only images and videos are supported, this is {mime_type}.",
        )
        return

    status = await message.reply("Downloading…")
    started = time.perf_counter()
    try:
        file = await bot.get_file(media.file_id, request_timeout=GET_FILE_TIMEOUT_S)
        path = Path(api.wrap_local_file.to_local(file.file_path))
        size = path.stat().st_size
    except Exception as e:
        # Raw server paths contain the token, so it is cut out of the error text.
        reason = f"{type(e).__name__}: {e}".replace(token, "<token>")
        Logger.warning("Telegram download failed", reason=reason)
        await status.edit_text("Download failed, see the bot's log.")
        return

    seconds = time.perf_counter() - started
    complete = media.file_size is None or size == media.file_size
    Logger.info(
        "Telegram file received",
        path=str(path),
        bytes=size,
        expected_bytes=media.file_size,
        mime_type=mime_type,
        media_group_id=message.media_group_id,
        duration_s=round(seconds, 1),
    )
    lines = [
        "Received" if complete else f"Size mismatch, expected {media.file_size:,} bytes",
        f"File: {path.relative_to(main_settings.TELEGRAM_FILES_PATH)}",
        f"Type: {mime_type}",
        f"Size: {size / 1_000_000:.1f} MB ({size:,} bytes)",
        f"Time: {seconds:.1f} s",
    ]
    if message.caption:
        lines.append(f"Caption: {message.caption}")
    if message.media_group_id:
        lines.append(f"Album: {message.media_group_id}")
    await status.edit_text("\n".join(lines)[:4096])


@dp.message()
async def on_other(message: Message) -> None:
    await message.answer("This demo only handles photos and videos.")


async def main() -> None:
    async with Bot(token=token, session=AiohttpSession(api=api)) as bot:
        me = await bot.get_me()
        Logger.info(
            "Demo bot started",
            username=me.username,
            api_url=main_settings.TELEGRAM_API_URL,
        )
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

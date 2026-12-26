"""Reading Telegram messages: the file one carries, the links in its text."""

import re
from urllib.parse import urlsplit

from aiogram.types import Message

from src.db.postgres.schemas import TelegramFile
from src.enums import Modality

_LINK_RE = re.compile(
    r"https?://\S+|(?<![\w@./])(?:www\.)?(?:instagram\.com|threads\.(?:com|net))/\S+",
    re.IGNORECASE,
)
_TRAILING_PUNCTUATION = ".,;:!?)]}>\"'»"


def telegram_file(message: Message) -> TelegramFile | None:
    """The photo, video, or image/video sent as a file; None for anything else."""
    if message.photo:
        # The same photo in several sizes; the last one is the largest.
        media, mime_type = message.photo[-1], "image/jpeg"
    elif message.video:
        media, mime_type = message.video, message.video.mime_type or "video/mp4"
    elif message.document:
        media, mime_type = message.document, message.document.mime_type or ""
    else:
        return None
    kind = mime_type.partition("/")[0]
    if kind not in (Modality.IMAGE, Modality.VIDEO):
        return None
    return TelegramFile(
        file_id=media.file_id,
        file_unique_id=media.file_unique_id,
        message_id=message.message_id,
        modality=Modality(kind),
        mime_type=mime_type,
    )


def find_links(text: str) -> list[str]:
    """Every link in `text`, once each, without share parameters, which differ on every share."""
    links = []
    for match in _LINK_RE.findall(text):
        url = match.rstrip(_TRAILING_PUNCTUATION)
        if "://" not in url:
            url = f"https://{url}"
        parts = urlsplit(url)
        links.append(f"https://{parts.netloc.lower()}{parts.path}")
    return list(dict.fromkeys(links))

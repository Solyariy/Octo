"""`AlbumCollector`: turn an album, which arrives as separate messages, back into one batch."""

import asyncio

from aiogram.types import Message

# Telegram marks neither an album's size nor its last item, so it ends after this long a silence.
ALBUM_WAIT_S = 1.5


class AlbumCollector:
    def __init__(self, wait_s: float = ALBUM_WAIT_S):
        self._wait_s = wait_s
        self._albums: dict[tuple[int, str], list[Message]] = {}

    async def collect(self, message: Message) -> list[Message] | None:
        """Every item's handler calls this: the last item's gets the whole album in the sender's
        order, all others get None."""
        key = (message.chat.id, message.media_group_id)
        album = self._albums.setdefault(key, [])
        album.append(message)
        await asyncio.sleep(self._wait_s)
        if album[-1] is not message:
            return None
        del self._albums[key]
        return sorted(album, key=lambda item: item.message_id)

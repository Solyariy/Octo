"""`MediaService`: keep a post's images and videos in the media store (`src.db.storage`) and record
each one as a `media_files` row, with its size, dimensions, duration and a JPEG thumbnail."""

import asyncio
import time
from pathlib import Path
from uuid import UUID

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import MediaFile, Post
from src.db.storage.manager import StorageManager
from src.db.storage.models import media_key, thumb_key
from src.enums import Modality
from src.services.errors import InvalidInputError
from src.utils.logs import Logger, LoggerMixin
from src.utils.media import (
    MediaProbe,
    guess_mime,
    image_thumbnail,
    probe_image,
    probe_video,
    video_thumbnail,
)

_STORABLE = (Modality.IMAGE, Modality.VIDEO)


class MediaService(LoggerMixin):
    def __init__(self, pg_manager: PostgresManager, storage: StorageManager):
        self._pg = pg_manager
        self._storage = storage

    async def store(
            self,
            post: Post,
            modality: Modality,
            media_index: int,
            source: Path,
            *,
            mime_type: str | None = None,
            telegram_file_unique_id: str | None = None,
            remove_source: bool = False,
    ) -> MediaFile:
        """Copy `source` into the store as the post's `modality` item `media_index` and record it.

        Storing the same item again replaces its object, thumbnail and row. Probe or thumbnail
        failures only leave those fields empty. `remove_source` deletes `source` once the row is
        committed (Telegram's downloaded copy); otherwise it stays in place.
        """
        if modality not in _STORABLE:
            raise InvalidInputError("Only images and videos can be stored")
        if not source.is_file():
            raise InvalidInputError("Media file is missing")
        started = time.perf_counter()
        key = media_key(
            user_id=post.user_id,
            post_id=post.id,
            post_created_at=post.created_at,
            modality=modality,
            media_index=media_index,
            suffix=source.suffix,
        )
        previous = next(
            (
                row
                for row in await self._pg.get_media_files_by_post(post.id)
                if row.modality == modality and row.media_index == media_index
            ),
            None,
        )
        probe, thumb = await asyncio.to_thread(
            _describe,
            source,
            modality,
        )

        stored = await self._storage.put(key, source)
        written = [key]
        try:
            stored_thumb_key = None
            if thumb is not None:
                stored_thumb_key = thumb_key(key)
                await self._storage.put(stored_thumb_key, thumb)
                written.append(stored_thumb_key)
            row = await self._pg.upsert_media_file(
                post_id=post.id,
                modality=modality,
                media_index=media_index,
                storage=self._storage.backend,
                storage_key=key,
                size_bytes=stored.size,
                mime_type=mime_type or guess_mime(source),
                width=probe.width,
                height=probe.height,
                duration_s=probe.duration_s,
                thumb_key=stored_thumb_key,
                telegram_file_unique_id=telegram_file_unique_id,
            )
        except Exception:
            # Keep whatever the existing row (if any) still points at; drop the rest.
            kept = {previous.storage_key, previous.thumb_key} if previous else set()
            await self._storage.delete([k for k in written if k not in kept])
            raise

        if previous is not None:
            # Same item stored under another suffix: the old objects are no longer referenced.
            stale = {previous.storage_key, previous.thumb_key} - {None, *written}
            await self._storage.delete(sorted(stale))
        if remove_source:
            source.unlink(missing_ok=True)
        self.log_info(
            "Media stored",
            post_id=str(post.id),
            modality=str(modality),
            media_index=media_index,
            bytes=row.size_bytes,
            thumbnail=row.thumb_key is not None,
            replaced=previous is not None,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
        return row

    async def list_for_post(self, post_id: UUID) -> list[MediaFile]:
        return await self._pg.get_media_files_by_post(post_id)

    def local_path(self, media_file: MediaFile) -> Path:
        """Filesystem path of the stored original (for the embedder and file responses)."""
        return self._storage.local_path(media_file.storage_key)

    def thumb_path(self, media_file: MediaFile) -> Path | None:
        if media_file.thumb_key is None:
            return None
        return self._storage.local_path(media_file.thumb_key)

    async def delete_for_post(self, post_id: UUID) -> int:
        """Remove the post's rows, then their objects; returns how many items were removed."""
        rows = await self._pg.delete_media_files_by_post(post_id)
        keys = [key for row in rows for key in (row.storage_key, row.thumb_key) if key]
        await self._storage.delete(keys)
        if rows:
            self.log_info(
                "Media deleted",
                post_id=str(post_id),
                items=len(rows),
            )
        return len(rows)


def _describe(source: Path, modality: Modality) -> tuple[MediaProbe, bytes | None]:
    """Probe + thumbnail, run in a worker thread; each failure is logged and left empty."""
    is_image = modality == Modality.IMAGE
    try:
        probe = probe_image(source) if is_image else probe_video(source)
    except Exception as e:
        Logger.warning(
            "Media probe failed",
            path=source.name,
            error=str(e),
        )
        probe = MediaProbe(
            None,
            None,
            None,
        )
    try:
        thumb = image_thumbnail(source) if is_image else video_thumbnail(source)
    except Exception as e:
        Logger.warning(
            "Thumbnail failed",
            path=source.name,
            error=str(e),
        )
        thumb = None
    return probe, thumb

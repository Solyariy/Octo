import asyncio
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

import obstore
from obstore.exceptions import AlreadyExistsError, NotFoundError
from obstore.store import LocalStore

from src.db.storage.schemas import StoredObject
from src.enums import StorageBackend
from src.utils.logs import LoggerMixin
from src.utils.media import guess_mime

# obstore reports a missing local file as the builtin, a missing remote object as its own error.
_MISSING = (FileNotFoundError, NotFoundError)


class StorageManager(LoggerMixin):
    """Key-addressed reads and writes on the app-scoped media store; raises on failure."""

    def __init__(self, store: LocalStore):
        self._store = store

    @property
    def backend(self) -> StorageBackend:
        return StorageBackend.LOCAL

    async def put(
            self,
            key: str,
            data: Path | bytes,
            *,
            overwrite: bool = True,
    ) -> StoredObject:
        """Write `data` (a file is streamed, its source left in place) at `key`.

        With `overwrite=False` an existing object is kept and returned as is.
        """
        # `LocalStore` rejects attributes (NotImplementedError); remote stores get a Content-Type.
        attributes = None if self._is_local else {"Content-Type": guess_mime(key)}
        try:
            await obstore.put_async(
                self._store,
                key,
                data,
                mode="overwrite" if overwrite else "create",
                attributes=attributes,
            )
        except AlreadyExistsError:
            self.log_info("Object exists, kept", key=key)
        return await self.head(key)

    async def head(self, key: str) -> StoredObject:
        meta = await obstore.head_async(self._store, key)
        return StoredObject(
            key=key,
            size=meta["size"],
            e_tag=meta["e_tag"],
        )

    async def exists(self, key: str) -> bool:
        try:
            await obstore.head_async(self._store, key)
        except _MISSING:
            return False
        return True

    async def delete(self, keys: Sequence[str]) -> None:
        """Delete every key; missing ones are ignored."""
        results = await asyncio.gather(
            *[obstore.delete_async(self._store, key) for key in keys],
            return_exceptions=True,
        )
        errors = [
            r for r in results if isinstance(r, BaseException) and not isinstance(r, _MISSING)
        ]
        if errors:
            raise errors[0]

    def local_path(self, key: str) -> Path:
        """Filesystem path of `key` (local store only): the embedder and `FileResponse` need one."""
        if not self._is_local or self._store.prefix is None:
            raise NotImplementedError(f"{self.backend} store has no local paths")
        parts = PurePosixPath(key).parts
        if not parts or any(part in ("..", "/") for part in parts):
            raise ValueError(f"Invalid key: {key!r}")
        return Path(self._store.prefix, *parts)

    @property
    def _is_local(self) -> bool:
        return isinstance(self._store, LocalStore)

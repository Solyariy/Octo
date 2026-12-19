"""Media store lifecycle: one obstore store for the app, entered by `services_lifespan`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from obstore.store import LocalStore

from src.settings import db_settings
from src.utils.logs import Logger


def build_media_store() -> LocalStore:
    """`LocalStore` rooted at `MEDIA_DIR_PATH` (created when missing); deletes prune empty dirs."""
    return LocalStore(
        prefix=db_settings.MEDIA_DIR_PATH,
        mkdir=True,
        automatic_cleanup=True,
    )


@asynccontextmanager
async def media_store_lifespan() -> AsyncIterator[LocalStore]:
    """App-scoped store. `LocalStore` holds no connection, so there is nothing to close; a remote
    store (e.g. obstore `GCSStore`) is built here instead and keeps the same contract."""
    store = build_media_store()
    Logger.info("Media store ready", root=str(store.prefix))
    yield store

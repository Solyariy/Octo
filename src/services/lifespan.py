"""`OctoServices` and `services_lifespan`: every connection and use-case service, for any entry
point (the FastAPI app and the Telegram bot).

`services_lifespan` is the single owner of every connection. It drives an `AsyncExitStack`, so
resources unwind in reverse order on any failure, including one raised out of `yield`: a
failure part-way through startup cannot leak an already-created client.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

import aiohttp
from aiogram import Bot

from src.db.postgres.init_db import postgres_lifespan
from src.db.postgres.manager import PostgresManager
from src.db.qdrant.init_db import init_qdrant_collections, qdrant_client_lifespan
from src.db.qdrant.manager import QdrantManager
from src.db.storage.init_db import media_store_lifespan
from src.db.storage.manager import StorageManager
from src.embedders.factory import get_embedding_manager
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.recipe_module.recipe_jobs import RecipeParseWorker
from src.services.pipelines.omni import OmniPipeline
from src.services.runtime.background import BackgroundRunner
from src.services.runtime.telegram_client import telegram_bot_lifespan
from src.services.use_cases.media import MediaService
from src.services.use_cases.posts import PostService
from src.services.use_cases.recipes import RecipeService
from src.services.use_cases.search import SearchService
from src.services.use_cases.tasks import TaskService
from src.services.use_cases.uploads import UploadService
from src.services.use_cases.users import UserService
from src.utils.logs import Logger


@dataclass(frozen=True)
class OctoServices:
    """App-scoped services; each method is one use case and raises only `ServiceError`s."""

    posts: PostService
    search: SearchService
    tasks: TaskService
    recipes: RecipeService
    users: UserService
    media: MediaService
    uploads: UploadService
    # Raw clients, for entry points that need them directly. `bot` is None without a token.
    bot: Bot | None
    pg_manager: PostgresManager
    aiohttp_client: aiohttp.ClientSession
    embedder: OmniEmbeddingManager


@asynccontextmanager
async def services_lifespan() -> AsyncIterator[OctoServices]:
    async with AsyncExitStack() as stack:
        _, session_factory = await stack.enter_async_context(postgres_lifespan())
        qdrant_client = await stack.enter_async_context(qdrant_client_lifespan())
        await init_qdrant_collections(qdrant_client)
        aiohttp_client = await stack.enter_async_context(aiohttp.ClientSession())
        media_store = await stack.enter_async_context(media_store_lifespan())
        bot = await stack.enter_async_context(telegram_bot_lifespan())

        # Loaded once and shared by the pipeline and search; downloads on first boot.
        embedder = get_embedding_manager(OmniPipeline.EMBEDDER)
        stack.callback(embedder.unload)
        await asyncio.to_thread(embedder.load_model)
        Logger.info("Embedder loaded", embedder=OmniPipeline.EMBEDDER.value)

        # Managers are stateless wrappers over the shared connections: one of each is enough.
        pg_manager = PostgresManager(session_factory)
        qdrant_manager = QdrantManager(qdrant_client)
        storage_manager = StorageManager(media_store)

        # Both stop before the clients and the embedder above (the stack unwinds in reverse):
        # the runner drains pipeline runs, the worker cancels the running recipe job.
        runner = await stack.enter_async_context(BackgroundRunner().running())
        recipe_worker = await stack.enter_async_context(
            RecipeParseWorker(pg_manager, aiohttp_client).running(),
        )

        media = MediaService(pg_manager=pg_manager, storage=storage_manager)
        posts = PostService(
            pg_manager=pg_manager,
            qdrant_manager=qdrant_manager,
            aiohttp_client=aiohttp_client,
            embedder=embedder,
            runner=runner,
            media=media,
            bot=bot,
        )
        yield OctoServices(
            posts=posts,
            search=SearchService(
                pg_manager=pg_manager,
                qdrant_manager=qdrant_manager,
                embedder=embedder,
            ),
            tasks=TaskService(pg_manager=pg_manager, posts=posts),
            recipes=RecipeService(pg_manager=pg_manager, worker=recipe_worker),
            users=UserService(pg_manager=pg_manager),
            media=media,
            uploads=UploadService(pg_manager=pg_manager, posts=posts),
            bot=bot,
            pg_manager=pg_manager,
            aiohttp_client=aiohttp_client,
            embedder=embedder,
        )

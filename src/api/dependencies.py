"""FastAPI dependencies over the clients `src.main`'s lifespan puts on `app.state`.

Routes take the `*Dep` aliases and never build a client, manager or pipeline themselves.
FastAPI caches each dependency per request, so a route and `OmniPipelineDep` share one manager.
"""

from typing import Annotated

import aiohttp
from fastapi import Depends, Request

from src.db.postgres.manager import PostgresManager
from src.db.qdrant.manager import QdrantManager
from src.embedders.managers.omni_manager import OmniEmbeddingManager
from src.services.omni_pipeline import OmniPipeline
from src.services.recipe_jobs import RecipeParseWorker


# App-scoped singletons, read straight off `app.state`.
async def get_aiohttp_client(request: Request) -> aiohttp.ClientSession:
    return request.app.state.aiohttp_client


async def get_embedder(request: Request) -> OmniEmbeddingManager:
    return request.app.state.embedder


async def get_recipe_worker(request: Request) -> RecipeParseWorker:
    return request.app.state.recipe_worker


# Per-request managers: cheap, stateless wrappers over the shared connection.
async def get_qdrant_manager(request: Request) -> QdrantManager:
    return QdrantManager(request.app.state.qdrant_client)


async def get_postgres_manager(request: Request) -> PostgresManager:
    return PostgresManager(request.app.state.postgres_sessionmaker)


AiohttpClientDep = Annotated[aiohttp.ClientSession, Depends(get_aiohttp_client)]
EmbedderDep = Annotated[OmniEmbeddingManager, Depends(get_embedder)]
RecipeWorkerDep = Annotated[RecipeParseWorker, Depends(get_recipe_worker)]
QdrantManagerDep = Annotated[QdrantManager, Depends(get_qdrant_manager)]
PostgresManagerDep = Annotated[PostgresManager, Depends(get_postgres_manager)]


# Services built from the above.
async def get_omni_pipeline(
        pg_manager: PostgresManagerDep,
        qdrant_manager: QdrantManagerDep,
        aiohttp_client: AiohttpClientDep,
        embedder: EmbedderDep,
) -> OmniPipeline:
    """Post pipeline for `POST /process/all` and task retries; routes schedule its `run`."""
    return OmniPipeline(
        pg_manager=pg_manager,
        qdrant_manager=qdrant_manager,
        aiohttp_client=aiohttp_client,
        embedder=embedder,
    )


OmniPipelineDep = Annotated[OmniPipeline, Depends(get_omni_pipeline)]

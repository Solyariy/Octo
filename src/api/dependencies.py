"""FastAPI dependencies over the `OctoServices` that `src.main`'s lifespan puts on `app.state`.

Routes take the `*ServiceDep` aliases and call one service method; they never build a client,
manager or pipeline. `PostgresManagerDep` exists only for JWT auth (`src.api.auth`).
"""

from typing import Annotated

from fastapi import Depends, Request

from src.db.postgres.manager import PostgresManager
from src.services.lifespan import OctoServices
from src.services.use_cases.posts import PostService
from src.services.use_cases.recipes import RecipeService
from src.services.use_cases.search import SearchService
from src.services.use_cases.tasks import TaskService


async def get_services(request: Request) -> OctoServices:
    return request.app.state.services


ServicesDep = Annotated[OctoServices, Depends(get_services)]


async def get_post_service(services: ServicesDep) -> PostService:
    return services.posts


async def get_search_service(services: ServicesDep) -> SearchService:
    return services.search


async def get_task_service(services: ServicesDep) -> TaskService:
    return services.tasks


async def get_recipe_service(services: ServicesDep) -> RecipeService:
    return services.recipes


async def get_postgres_manager(services: ServicesDep) -> PostgresManager:
    return services.pg_manager


PostServiceDep = Annotated[PostService, Depends(get_post_service)]
SearchServiceDep = Annotated[SearchService, Depends(get_search_service)]
TaskServiceDep = Annotated[TaskService, Depends(get_task_service)]
RecipeServiceDep = Annotated[RecipeService, Depends(get_recipe_service)]
PostgresManagerDep = Annotated[PostgresManager, Depends(get_postgres_manager)]

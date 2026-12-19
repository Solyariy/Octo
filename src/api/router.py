"""`main_router`, the one router `src.main` mounts: it only includes the modules in `routes/`.

Auth is chosen per route module: user routes take `CurrentUserDep` (bearer JWT), `/api/recipes`
takes `X-API-Key`, and `GET /health` and `POST /auth/token` take nothing.
"""

from fastapi import APIRouter

from src.api.routes.auth import auth_router
from src.api.routes.health import health_router
from src.api.routes.posts import posts_router
from src.api.routes.recipes import recipes_router
from src.api.routes.search import search_router
from src.api.routes.tasks import tasks_router

main_router = APIRouter()
main_router.include_router(health_router)
main_router.include_router(auth_router)
main_router.include_router(posts_router)
main_router.include_router(search_router)
main_router.include_router(tasks_router)
main_router.include_router(recipes_router)

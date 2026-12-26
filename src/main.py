from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from src.api.errors import register_error_handlers
from src.api.middleware import trace_requests
from src.api.router import main_router
from src.services.container import services_lifespan
from src.telegram.bot import OctoBot


@asynccontextmanager
async def lifespan(app: FastAPI):
    """`services_lifespan` owns every connection; the app only publishes it on `app.state`.

    Interrupted tasks resume after the bot listens for finished tasks, so it can report them, and
    before it polls, so none of its new tasks is taken for an interrupted one.
    """
    async with services_lifespan() as services:
        app.state.services = services
        bot = OctoBot(services)
        await services.posts.resume_interrupted()
        async with bot.running():
            yield


app = FastAPI(lifespan=lifespan)
app.middleware("http")(trace_requests)
register_error_handlers(app)

app.include_router(router=main_router)

if __name__ == "__main__":
    uvicorn.run(
        app,
        port=8123,
        host="localhost",
        loop="uvloop",
    )

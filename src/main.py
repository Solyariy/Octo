from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from src.api.errors import register_error_handlers
from src.api.middleware import trace_requests
from src.api.router import main_router
from src.services.container import services_lifespan


@asynccontextmanager
async def lifespan(app: FastAPI):
    """`services_lifespan` owns every connection; the app only publishes it on `app.state`."""
    async with services_lifespan() as services:
        app.state.services = services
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

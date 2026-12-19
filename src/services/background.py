"""`BackgroundRunner`: fire-and-forget work owned by the services lifespan, not by a request.

Replaces FastAPI's `BackgroundTasks`, so any entry point (API route, Telegram bot) can start
work such as `OmniPipeline.run` and return at once. `asyncio.create_task` copies the caller's
contextvars, so the work keeps the caller's `LOG_ID`.
"""

import asyncio
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from typing import Any

from src.utils.logs import LoggerMixin

# How long shutdown waits for running work before cancelling it.
BACKGROUND_DRAIN_S = 30


class BackgroundRunner(LoggerMixin):
    def __init__(self):
        # Strong references: the event loop keeps only weak ones, so an unreferenced task
        # can be garbage-collected mid-run.
        self._tasks: set[asyncio.Task] = set()

    def spawn(self, coro: Coroutine[Any, Any, None], name: str) -> asyncio.Task:
        """Start `coro` now; it must handle its own errors (an escaped one is only logged)."""
        task = asyncio.create_task(coro, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._on_done)
        return task

    def _on_done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            self.log_error(
                "Background task failed",
                error=task.exception(),
                task=task.get_name(),
            )

    @asynccontextmanager
    async def running(self) -> AsyncIterator["BackgroundRunner"]:
        """On exit, wait up to `BACKGROUND_DRAIN_S` for running work, then cancel the rest."""
        try:
            yield self
        finally:
            await self._drain()

    async def _drain(self) -> None:
        if not self._tasks:
            return
        pending = set(self._tasks)
        self.log_info(
            "Draining background tasks",
            tasks=len(pending),
            timeout_s=BACKGROUND_DRAIN_S,
        )
        _, still_running = await asyncio.wait(pending, timeout=BACKGROUND_DRAIN_S)
        for task in still_running:
            task.cancel()
        if still_running:
            await asyncio.wait(still_running)
            self.log_warning(
                "Background tasks cancelled at shutdown",
                tasks=sorted(t.get_name() for t in still_running),
            )

from pathlib import Path

import aiofiles
import aiohttp
from tenacity import RetryError


async def download_file(url: str, aiohttp_client: aiohttp.ClientSession) -> bytes:
    async with aiohttp_client.get(
        url=url,
        headers={"User-Agent": "octo-smoke-test/0.1"},
        raise_for_status=True,
    ) as response:
        data = await response.read()
        return data


async def download_and_save_file(
        url: str,
        destination: Path,
        aiohttp_client: aiohttp.ClientSession,
):
    async with (
        aiohttp_client.get(
            url=url,
            headers={"User-Agent": "octo-smoke-test/0.1"},
            raise_for_status=True,
        ) as response,
        aiofiles.open(destination, "wb") as file,
    ):
        async for data in response.content.iter_chunked(1024):
            await file.write(data)
    return destination


def describe_error(error: BaseException | str) -> str:
    """`Type: message` for storing as a failure reason (`task_posts.error`, `recipe_parses.error`)."""
    if isinstance(error, str):
        return error
    # Tenacity wraps the real cause; `RetryError[<Future ...>]` says nothing about it.
    if isinstance(error, RetryError) and (cause := error.last_attempt.exception()) is not None:
        return f"{describe_error(cause)} (after {error.last_attempt.attempt_number} attempts)"
    return f"{type(error).__name__}: {error}"

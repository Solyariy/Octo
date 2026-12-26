"""Reel preparation: `RECIPES_TEMP_DIR_PATH/media/<shortcode>/{video.mp4, caption.txt, meta.json}`.

Downloads are a durable cache, never deleted, so each reel hits Instagram at most once.
"""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import aiohttp

from src.link_scrapers.scrapers.instagram_common import download_reel, extract_shortcode
from src.link_scrapers.scrapers.instagram_html import fetch_reel
from src.settings import main_settings
from src.utils.logs import Logger


def media_dir(shortcode: str) -> Path:
    return main_settings.RECIPES_TEMP_DIR_PATH / "media" / shortcode


@dataclass
class Reel:
    shortcode: str
    url: str
    video: Path
    caption: str


def read_urls(path: Path) -> list[str]:
    lines = (line.strip() for line in path.read_text().splitlines())
    return [line for line in lines if line and not line.startswith("#")]


async def prepare_reel(url: str, session: aiohttp.ClientSession) -> Reel:
    """Return a cached reel; otherwise reuse a `cli.instagram_html` download or scrape it.

    Downloads are never deleted, so each reel hits Instagram at most once.
    """
    shortcode = extract_shortcode(url)
    cached = load_reel(shortcode)
    if cached is not None:
        return cached
    directory = media_dir(shortcode)
    meta = {"url": url, "shortcode": shortcode, "username": None}
    if not _reuse_instagram_download(shortcode, directory):
        data = await fetch_reel(url, session=session)
        if not data.video_url:
            raise ValueError(f"{shortcode} has no video")
        await download_reel(
            data,
            directory,
            session,
        )
        meta["username"] = data.username
    (directory / "meta.json").write_text(json.dumps(meta, indent=2))
    return load_reel(shortcode)


def _reuse_instagram_download(shortcode: str, directory: Path) -> bool:
    """Copy `INSTAGRAM_TEMP_DIR_PATH/<shortcode>/{video.mp4,caption.txt}` if both exist."""
    source = main_settings.INSTAGRAM_TEMP_DIR_PATH / shortcode
    names = ("video.mp4", "caption.txt")
    if not all((source / n).exists() for n in names):
        return False
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy2(source / name, directory / name)
    Logger.info(
        event="[reels]",
        msg="reused instagram download",
        reel=shortcode,
        source=str(source),
    )
    return True


def load_reel(shortcode: str) -> Reel | None:
    directory = media_dir(shortcode)
    video, caption, meta = (directory / n for n in ("video.mp4", "caption.txt", "meta.json"))
    if not (video.exists() and caption.exists() and meta.exists()):
        return None
    return Reel(
        shortcode=shortcode,
        url=json.loads(meta.read_text())["url"],
        video=video,
        caption=caption.read_text(),
    )

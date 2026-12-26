"""Parse reels with a named config from `pipeline-configs.yaml` (`make run`).

Run with:

    uv run python -m cli.recipe_run <name-or-keyword> (--urls "<url1>,<url2>" | --file seeds.txt)
        [--configs pipeline-configs.yaml] [--force-av]

`--file` is a path, or a file name under `seeds/`; one url per line, `#` comments. Every model runs
on the GPU PC through llama-swap. Reels are prepared into `temp/recipes/media/<shortcode>`
(cached, never re-scraped); each `ParseResult` goes to
`temp/recipes/parsed/<config>/<shortcode>_<UTC>.json` (UTC time the parse finished, so re-runs never
overwrite). Exits 1 if any reel gave no recipe.
"""

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path

import aiohttp

from src.recipe_module.pipelines.configs import DEFAULT_CONFIGS_PATH, find_pipeline_config
from src.recipe_module.reels.store import Reel, prepare_reel, read_urls
from src.settings import main_settings


def _urls(args: argparse.Namespace) -> list[str]:
    if args.urls:
        return [url.strip() for url in args.urls.split(",") if url.strip()]
    path = args.file
    if not path.exists():
        path = main_settings.ROOT_PATH / "seeds" / args.file
    return read_urls(path)


async def _prepare(urls: list[str]) -> list[Reel]:
    async with aiohttp.ClientSession() as session:
        return [await prepare_reel(url, session) for url in urls]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("name", help="Config name or one of its keywords")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--urls", help="Comma-separated reel urls or shortcodes")
    source.add_argument(
        "--file",
        type=Path,
        help="Url list: a path or a file name in seeds/",
    )
    parser.add_argument(
        "--configs",
        type=Path,
        default=DEFAULT_CONFIGS_PATH,
    )
    parser.add_argument(
        "--force-av",
        action="store_true",
        help="Run audio+OCR even after a caption hit",
    )
    args = parser.parse_args()

    try:
        named = find_pipeline_config(args.name, args.configs)
    except (KeyError, ValueError) as exc:
        parser.error(str(exc).strip('"'))
    urls = _urls(args)
    if not urls:
        parser.error("no urls given")
    out_dir = main_settings.RECIPES_TEMP_DIR_PATH / "parsed" / named.name
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Config {named.name} ({named.config.pipeline.kind}): {named.config.models}")

    reels = asyncio.run(_prepare(urls))
    pipeline = named.config.build()
    failed = 0
    try:
        for reel in reels:
            result = pipeline.parse(
                reel.video,
                reel.caption,
                force_av=args.force_av,
            )
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            out = out_dir / f"{reel.shortcode}_{stamp}.json"
            out.write_text(result.model_dump_json(indent=2))
            recipe = result.recipe
            failed += recipe is None
            title = (
                f"{recipe.title!r}, {len(recipe.ingredients)} ingredients"
                if recipe
                else "NO RECIPE"
            )
            seconds = sum(result.stage_seconds.values())
            print(
                f"{reel.shortcode}: {title} via {result.path} in {seconds:.1f} s -> {out}",
            )
    finally:
        pipeline.unload()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

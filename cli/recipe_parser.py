"""Parse one cooking reel into a recipe JSON with a pipeline from `src.recipe_parser.pipelines`.

Run with:

    uv run python -m cli.recipe_parser <reel-url | shortcode | video.mp4> \
        [--caption-file caption.txt] [--pipeline asr-ocr-qwen27b] [--asr/--ocr/--slm <model>]
        [--force-av] [--out result.json]

Every model runs on the GPU PC through llama-swap (`LLAMA_SWAP_URL`); this machine only scrapes,
decodes audio/frames and sends requests. A url/shortcode is prepared into
`temp/recipes/media/<shortcode>` first (cached). Prints the full `ParseResult` JSON; exits 1 when
no recipe could be produced.
"""

import argparse
import asyncio
from pathlib import Path

import aiohttp

from src.recipe_module.models_.registry import ParserModelsEnum, ParserRole, models_for
from src.recipe_module.pipelines import DEFAULT_PIPELINE, PIPELINES
from src.recipe_module.reels.store import Reel, prepare_reel


async def _resolve(target: str) -> Reel:
    path = Path(target)
    if path.exists():
        return Reel(
            shortcode=path.stem,
            url=str(path),
            video=path,
            caption="",
        )
    async with aiohttp.ClientSession() as session:
        return await prepare_reel(target, session)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("target", help="Reel url, shortcode or local video path")
    parser.add_argument(
        "--caption-file",
        type=Path,
        help="Caption for a local video",
    )
    parser.add_argument(
        "--pipeline",
        default=DEFAULT_PIPELINE,
        choices=list(PIPELINES),
    )
    for role in ParserRole:
        parser.add_argument(
            f"--{role}",
            choices=[m.value for m in models_for(role)],
            help=f"Override the pipeline's {role} model (only if the pipeline has that role)",
        )
    parser.add_argument(
        "--out",
        type=Path,
        help="Also write the ParseResult JSON here (stdout carries log lines too)",
    )
    parser.add_argument(
        "--force-av",
        action="store_true",
        help="Run audio+OCR even after a caption hit",
    )
    args = parser.parse_args()

    reel = asyncio.run(_resolve(args.target))
    caption = args.caption_file.read_text() if args.caption_file else reel.caption
    overrides = {
        role: ParserModelsEnum(getattr(args, role))
        for role in ParserRole
        if getattr(
            args,
            role,
        )
    }
    pipeline = PIPELINES[args.pipeline].build(overrides)
    try:
        result = pipeline.parse(
            reel.video,
            caption,
            force_av=args.force_av,
        )
    finally:
        pipeline.unload()
    payload = result.model_dump_json(indent=2)
    print(payload)
    if args.out:
        args.out.write_text(payload)
        print(f"Saved ParseResult to {args.out}")
    return 0 if result.recipe is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())

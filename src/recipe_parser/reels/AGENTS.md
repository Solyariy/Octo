# src/recipe_parser/reels DOX

## Purpose

- Get each reel's video and description onto disk once, then serve it from there. This is the input side of every parse, used by `RecipeParseWorker`, the benchmark and the recipe CLIs

## Ownership

- `store.py` — `Reel` (shortcode, url, video path, caption), `prepare_reel` (async: cache → reuse → scrape), `load_reel` (cache only; `None` if incomplete), `media_dir`, and `read_urls` (url list files: one per line, `#` comments)

## Local Contracts

- Layout: `RECIPES_TEMP_DIR_PATH/media/<shortcode>/{video.mp4, caption.txt, meta.json}`. A reel counts as cached only when all three files exist, and `meta.json` is written last
- Scraped data is a durable local cache, never deleted for tests. `prepare_reel` returns the cached reel if it is complete. Otherwise it copies an existing `INSTAGRAM_TEMP_DIR_PATH/<shortcode>/{video.mp4,caption.txt}` (from `cli.instagram_html`), and only if there is none does it scrape through `src.link_scrapers` (`fetch_reel` + `download_reel`). Each reel therefore hits Instagram at most once
- Instagram reels only. A reel without a video raises `ValueError`; scraper errors (`ScraperStatusError`) propagate to the caller
- No model or pipeline imports here

## Verification

- `uv run python -m cli.recipe_bench prepare [--file ...]` (cached reels are skipped without a request)

## Child DOX Index

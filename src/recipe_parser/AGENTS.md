# src/recipe_parser DOX

## Purpose

- Turn a downloaded cooking reel (video + description) into a validated English `Recipe` JSON, and benchmark parsing pipelines for it. Every model (ASR, OCR, SLM) runs on the GPU PC through llama-swap (`LLAMA_SWAP_URL`); this machine only scrapes, decodes audio/frames and sends HTTP requests. Not used by `OmniPipeline`

## Ownership

- The empty `__init__.py`, the layering below, and the package's public surface; each subfolder owns its own modules (see Child DOX Index)
- Public surface (moving or renaming any of these is a change in `src/` or `cli/` too):
  - `src.services.recipe_jobs.RecipeParseWorker` (`/api/recipes`): `reels.store.prepare_reel`, `pipelines.configs.find_pipeline_config`, `pipelines.base.ParsePipeline.parse`, `recipe.schemas.ParseResult`
  - `src.api.routes.recipes`: `pipelines.configs.find_pipeline_config` / `load_pipeline_configs`
  - `src.db.postgres` and `src.services.schemas`: `recipe.schemas.ParseResult` / `Recipe` / `ParsePath`
  - `cli/recipe_*.py`: `pipelines` (`PIPELINES`, `DEFAULT_PIPELINE`, `configs`), `reels.store`, `models.registry`, `models.roles.build_model`, `bench.runner`, `bench.reports`, `recipe.schemas`

## Local Contracts

- Layers, in order: `recipe/` (pure: no network, no models) → `models/` → `stages/` → `pipelines/` → `bench/`. A module imports only from its own layer or earlier ones, never from a later one. `reels/` stands outside the chain (it imports only `src.link_scrapers`, settings and logs) and is used by `bench/` and the callers above
- Import from the defining module (`from src.recipe_parser.recipe.schemas import Recipe`); subpackage `__init__.py` files stay empty, except `pipelines/__init__.py` (the `PIPELINES` registry)
- Remote only: no model weights load on this machine, and no local inference backend (transformers, MLX, local `llama-server`) may be added back. Every model call goes through `models/llama_swap.py`
- Languages: input is English or Ukrainian, never Russian; heuristics, prompts and ASR language handling know only these two. Every recipe value is English; transcripts and OCR lines stay in their source language
- Audio is decoded by `src.utils.audio.load_audio` (PyAV), never torchcodec; keyframes come from `src.utils.video.sample_keyframes`
- A new folder here is a new layer: give it an `AGENTS.md` and place it in the layer list above

## Work Guidance

- Tune thresholds and sampling constants from benchmark results, not by guess (which ones: `recipe/AGENTS.md`, `stages/AGENTS.md`)

## Verification

- `uv run python -m cli.recipe_bench list` imports every layer and needs no PC
- `uv run python -m cli.recipe_bench check-models` (PC reachable, every model served)
- `uv run python -m cli.recipe_parser DcqUwgqugH2 --pipeline asr-ocr-qwen27b --force-av`
- `uv run python -m cli.recipe_bench prepare` → `check-models` → `run` (details in `cli/AGENTS.md`)

## Child DOX Index

- `recipe/AGENTS.md` — the `Recipe` contract and run records, the caption gate, every prompt, and SLM JSON output validation; pure Python
- `models/AGENTS.md` — the model registry (`ParserModelsEnum` → llama-swap ID), the stdlib llama-swap client, the role wrappers and their load/unload lifecycle
- `stages/AGENTS.md` — the stage functions that pipelines and the benchmark compose: SLM runs with JSON retries, plus ASR, OCR and single-pass media handling
- `pipelines/AGENTS.md` — the caption-first `ParsePipeline` flow, one module per approach, the `PIPELINES` registry, and named YAML configs
- `reels/AGENTS.md` — reel acquisition and the durable `media/<shortcode>` cache
- `bench/AGENTS.md` — the stage-major benchmark runner, the ASR/OCR stage cache, and run reports

# src/recipe_parser/bench DOX

## Purpose

- Compare `PIPELINES` on prepared reels: stage timings, JSON failures, and recipes laid out for judging (the t and q targets in `docs/recipe-goal.md`)

## Ownership

- `runner.py` — `run_bench` (stage-major), `ReelResult`, `BenchRun`
- `stage_cache.py` — `read_cache` / `write_cache` for ASR/OCR outputs under `RECIPES_TEMP_DIR_PATH/cache/{asr,ocr}/<model slug>/<shortcode>.json`
- `reports.py` — `write_reports` and `summarize` (summary.csv, results.jsonl, pipelines.json, judge/*.md)

## Local Contracts

- Stage-major: each media model runs over every reel missing from its cache, then each SLM runs over every reel, so llama-swap swaps each model in once per run. Delete a cache folder to re-measure; cached stage times are the times originally measured
- The runner calls stage functions directly, not `ParsePipeline.parse`, so one caption run is shared by every pipeline on the same SLM, and combine always runs, so both paths are measured
- A pipeline without a role gets no evidence or timing for it. Only pipelines whose final step is caption + combine on an SLM can run; a pipeline without an `slm` role, or with a different final step (such as `single-pass`), needs its own step in `run_bench` first
- `pipeline_seconds` follows the production rule: only the caption time when the caption gave a complete recipe, else the sum of every stage
- Run output goes to `RECIPES_TEMP_DIR_PATH/runs/<UTC>/`: `results.jsonl` (all attempts and raw outputs), `summary.csv`, `pipelines.json`, and `judge/<shortcode>.md` (the evidence and every pipeline's recipe, for manual LLM-judge scoring)

## Verification

- `uv run python -m cli.recipe_bench prepare` → `check-models` → `run [--pipelines a,b] [--limit N]` (details in `cli/AGENTS.md`)

## Child DOX Index

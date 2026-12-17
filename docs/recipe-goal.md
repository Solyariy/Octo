# Recipe Goal

*Created: 2026-11-26. Model results are in `docs/models-benchmarks.md`, and project status is in `docs/current-state.md`.*

## Focus

- Octo is focused on scraping recipes and parsing them with SLMs into the English `Recipe` JSON (`src/recipe_parser/recipe/schemas.py`).
- **Current scope:** Instagram reels only. Other sources (Threads, YouTube, links) are out of scope until reels work.

## Target variables

Every pipeline (ASR + OCR + SLM combination) and every new model entry is judged on two variables:

- **t:** the time spent parsing one reel.
- **q:** the quality of the parsed result.

## Plan

1. **Define t and q deterministically.** The same inputs must always give the same t and q, measured the same way, with no hand review and no LLM judge.
   - **t:** decide which steps count (scraping and download, ASR, OCR, SLM including retries), whether model load and warm-up count, and the hardware it is reported for (PC CUDA or Mac MLX).
   - **q:** score the output against a hand-checked reference `Recipe` for each reel, with explicit rules for matching dishes, ingredients, quantities, units and steps, and for valid JSON, missing items and invented items. It must handle multi-recipe reels and Ukrainian input.
2. **Build the benchmark on top of those definitions.** It runs any new pipeline or model entry over a fixed reel set, reports t and q, and makes results comparable across runs.

## Current state

- `src/recipe_parser/bench/` (run through `cli.recipe_bench`) already runs pipelines over the reels in `seeds/seed_urls_recipies.txt` and records stage timings. It is the starting point for step 2.
- q does not exist yet: quality in `docs/models-benchmarks.md` was reviewed by hand, and there are no reference recipes.

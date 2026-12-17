# src/recipe_parser/recipe DOX

## Purpose

- Define what a recipe is and how text becomes one, without network or model calls: the `Recipe` output contract, the caption gate, every prompt, and validation of raw SLM output

## Ownership

- `schemas.py` — `Recipe` (+ `Ingredient`, `Step`, `Temperature`). `Recipe` is also the public webhook body for other services, so a field change is an API change: update `docs/recipe-api.md`. Also `Evidence`, `Attempt`, `SlmRun`, `ParseResult` (stored as JSONB by `db/postgres`), `ErrorKind`, `ParsePath`. `Recipe.is_complete()` needs ≥`MIN_INGREDIENTS` (3) ingredients and ≥`MIN_STEPS` (1) step
- `heuristics.py` — `caption_signal` / `CaptionSignal`, the regex gate deciding whether the description is worth an SLM parse (`GATE_THRESHOLD`)
- `prompts.py` — `SYSTEM_PROMPT` (embeds `RECIPE_SHAPE`), the caption/combine/single-pass/retry message builders, the `Message` type, plus `OCR_PROMPT` and `ASR_LANGUAGES` (used by `../../../models_`)
- `json_output.py` — `parse_recipe` / `extract_json` and `RecipeOutputError(kind=parse|validation)`

## Local Contracts

- The bottom layer: imports nothing from other `recipe_parser` folders
- Recipe models (`StrictModel`) forbid unknown keys, so a wrapped object (`{"Recipe": {...}}`) or an echoed JSON Schema is a validation error, never a silently empty recipe
- The system prompt shows `RECIPE_SHAPE` (a type template), not the JSON Schema. `prompts.py` fails at import if its keys drift from the `Recipe` fields, so edit both together
- Quantities are optional and never make a recipe incomplete
- No constrained decoding or JSON repair: `extract_json` only strips `<think>` blocks and code fences and takes the outermost `{...}`. JSON failures are a benchmark metric
- `single_pass_messages` puts the text first, then the frames, then the audio (Gemma 4 wants audio after the text)
- Heuristic keywords and units cover English and Ukrainian only

## Work Guidance

- Tune `GATE_THRESHOLD` from benchmark results, not by guess

## Verification

- `uv run python -c "import src.recipe_parser.recipe.prompts"` fails if `RECIPE_SHAPE` drifts from `Recipe`

## Child DOX Index

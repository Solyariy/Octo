# src/recipe_parser/pipelines DOX

## Purpose

- Parse one reel end to end: the shared caption-first flow, one module per parsing approach, and how approaches are named (`PIPELINES` for the benchmark and `cli.recipe_parser`; `pipeline-configs.yaml` for `make run` and `/api/recipes`)

## Ownership

- `base.py` — `ParsePipeline` (caption-first `parse`, abstract `caption_generator` + `parse_media`, `unload`) and `PipelineConfig` (a pipeline class + one model per role, `build(overrides)`)
- `asr_ocr_slm.py` — `AsrOcrSlmPipeline` (`asr-ocr-slm`): the Whisper transcript, keyframe OCR and caption go into one combine SLM run. Stage times are `asr`, `ocr` and `combine`
- `single_pass.py` — `SinglePassPipeline` (`single-pass`, role `slm` only): the caption, keyframes and audio clips go to an `omni` SLM in one request. No Whisper and no OCR; `Evidence` keeps only the caption. Stage times are `media` (decode) and `single_pass`
- `configs.py` — loads named configs from the root `pipeline-configs.yaml`. Each has `pipeline` (a `kind` in `PIPELINE_KINDS`), `components` (role → `ParserModelsEnum` slug) and optional `keywords` aliases. `find_pipeline_config(name)` matches names first, then keywords. Names and keywords must be unique across configs
- `__init__.py` — `PIPELINES` (names are `<kind prefix>-<slm>`) and `DEFAULT_PIPELINE` (`asr-ocr-qwen27b`)

## Local Contracts

- A new approach is a `ParsePipeline` subclass in its own `<kind>.py`, with a `kind` and the `roles` it needs. Add it to `configs.PIPELINE_KINDS`, and to `PIPELINES` only once `bench/runner.py` can run it. Planned: ASR + SLM without OCR
- `single-pass` is configured only in `pipeline-configs.yaml`, not in `PIPELINES`, because `run_bench` cannot run it yet
- `ParsePipeline.parse` owns the shared flow: caption gate → `caption_generator` parses the description → a complete recipe returns with `path="caption"`, unless `force_av` is set. Otherwise `parse_media` fills `Evidence` and `stage_seconds` and returns the final SLM run (`path="av"`). Under `force_av`, a complete caption recipe still wins
- Single pass needs an `omni` SLM (the pipeline rejects others). Its llama-swap entry needs `--mmproj` and room for the media tokens (`gemma4-12b`: ctx 32768)
- Models are built lazily: no request is sent until a stage calls `load()`. Callers own `unload()`

## Verification

- `uv run python -m cli.recipe_bench list` prints `PIPELINES` (no PC needed)
- `uv run python -m cli.recipe_parser <reel> --pipeline asr-ocr-qwen27b --force-av`
- `make run name=<config|keyword> urls="<url>"` for a `pipeline-configs.yaml` config

## Child DOX Index

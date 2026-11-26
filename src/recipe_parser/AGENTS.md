# src/recipe_parser DOX

## Purpose

- Turn a downloaded cooking reel (video + description) into a validated English `Recipe` JSON, and benchmark parsing pipelines for it. Every model (ASR, OCR, SLM) runs on the GPU PC through llama-swap (`LLAMA_SWAP_URL`); this machine only scrapes, decodes audio/frames and sends HTTP requests. Not wired into the API or `OmniPipeline` yet

## Ownership

- `schemas.py` — `Recipe` (+ `Ingredient`, `Step`, `Temperature`), `Evidence`, `Attempt`, `SlmRun`, `ParseResult`; `Recipe.is_complete()` (≥3 ingredients, ≥1 step)
- `heuristics.py` — `caption_signal`, the regex gate deciding whether the description is worth an SLM parse (`GATE_THRESHOLD`)
- `prompts.py` — system/caption/combine/retry prompts (schema embedded from `Recipe`), `OCR_PROMPT`, `ASR_LANGUAGES`
- `json_output.py` — `parse_recipe` / `extract_json` and `RecipeOutputError(kind=parse|validation)`
- `models.py` — `ParserModelsEnum` (slug values) + `PARSER_MODEL_CONFIG` (`ParserModelSpec`: role, `swap_id`, repo), `models_for(role)`
- `llama_swap.py` — stdlib HTTP client: `served_models`, `chat` (greedy, `enable_thinking=False`), `image_part`, `wav_bytes`, `transcribe` (multipart `/v1/audio/transcriptions`), `unload_all`
- `roles.py` — `ParserModel` lifecycle (`check`/`load`/`unload`) and the role wrappers `Transcriber` / `FrameReader` / `TextGenerator`, `build_model`, `restrict_language`
- `stages.py` — stage functions shared by all pipelines: `run_slm`, `parse_caption`, `transcribe_video`, `read_screen`, `dedupe_lines`, `combine`
- `pipelines/` — one module per parsing approach (see Local Contracts); `__init__.py` holds the `PIPELINES` registry and `DEFAULT_PIPELINE`
  - `base.py` — `ParsePipeline` (caption-first `parse`, abstract `caption_generator` + `parse_media`) and `PipelineConfig` (pipeline class + one model per role, `build(overrides)`)
  - `asr_ocr_slm.py` — `AsrOcrSlmPipeline`: Whisper transcript + keyframe OCR + caption → one combine SLM run
- `reels.py` — `Reel`, `prepare_reel` / `load_reel` / `read_urls`, the `media/<shortcode>` cache
- `bench.py` — stage-major `run_bench`, the ASR/OCR stage cache, `ReelResult` / `BenchRun`
- `reports.py` — `write_reports`, `summarize` (summary.csv, results.jsonl, pipelines.json, judge/*.md)

## Local Contracts

- Remote only: no model weights load on this machine, and no local inference backend (transformers, MLX, local `llama-server`) may be added back. A new model is a llama-swap entry in the PC's `~/Work/llama/config.yaml` plus an enum member + spec here (`swap_id` = that llama-swap ID; import fails without a spec). Quant, context, mmproj and `--n-cpu-moe` live in the PC config only
- Pipelines: each approach is a `ParsePipeline` subclass in its own `pipelines/<kind>.py` with a `kind` and the `roles` it needs, registered in `PIPELINES` as `<kind prefix>-<slm>` (`asr-ocr-*` today; planned: ASR + SLM without OCR, a single visual model). `ParsePipeline.parse` owns the shared flow: caption gate → `caption_generator` parses the description → a complete recipe returns with `path="caption"` unless `force_av`; otherwise `parse_media` fills `Evidence` + `stage_seconds` and returns the final SLM run (`path="av"`). Quantities are optional and never make a recipe incomplete
- Model lifecycle: `load()` sends a tiny warm-up (1-token chat, or 1 s of silence for ASR) so llama-swap swaps the model in; that time accumulates in `load_seconds`, never in stage time. Every stage calls `load()` first, because llama-swap holds one model at a time and an earlier stage may have swapped it out. `check()` verifies `/v1/models` serves `swap_id`; `unload()` POSTs `/api/models/unload` (best effort; `ttl: 600` unloads anyway)
- ASR is whisper.cpp `whisper-server` behind llama-swap: 16 kHz mono WAV, `language=auto`, `verbose_json`. Language: input is English or Ukrainian, never Russian. If the most likely language (`language_probabilities`) is neither, the audio is re-transcribed as the likelier of `en`/`uk`. Every recipe value is English; transcripts and OCR lines stay in their source language. Heuristics only know these two languages
- OCR frames go to the VLM as base64 JPEG `image_url` parts with `OCR_PROMPT`, one request per keyframe (`sample_keyframes`, ≤`MAX_KEYFRAMES`); audio is decoded by `src.utils.audio.load_audio` (PyAV), never torchcodec
- Every SLM stage goes through `run_slm`: up to `MAX_JSON_ATTEMPTS` (3), each failure appended as an `Attempt` and fed back via the retry prompt. No constrained decoding or JSON repair: JSON failures are a benchmark metric
- Recipe models (`StrictModel`) forbid unknown keys, so a wrapped object (`{"Recipe": {...}}`) or an echoed JSON Schema is a validation error, never a silently empty recipe. The system prompt shows `RECIPE_SHAPE` (a type template), not the JSON Schema; `prompts.py` fails at import if its keys drift from `Recipe` fields
- Scraped data is a durable local cache, never deleted for tests: `prepare_reel` returns `RECIPES_TEMP_DIR_PATH/media/<shortcode>` if complete, else copies an existing `INSTAGRAM_TEMP_DIR_PATH/<shortcode>/{video.mp4,caption.txt}` (from `cli.instagram_html`), and only then scrapes, so each reel hits Instagram at most once
- Benchmark is stage-major (each model swapped in once per run). ASR/OCR outputs cache per model under `RECIPES_TEMP_DIR_PATH/cache/{asr,ocr}/<slug>/<shortcode>.json` (delete a folder to re-measure); a pipeline without a role gets no evidence or timing for it. It supports pipelines whose final step is caption + combine on an SLM; a pipeline without an `slm` role needs its own step in `run_bench` first. `pipeline_seconds` follows the production rule (caption time only on a caption hit); cached stage times are the originally measured ones
- Run output `RECIPES_TEMP_DIR_PATH/runs/<UTC>/`: `results.jsonl` (all attempts and raw outputs), `summary.csv`, `pipelines.json`, `judge/<shortcode>.md` (evidence + every pipeline's recipe, for manual LLM-judge scoring)

## Work Guidance

- Qwen3-ASR is excluded: it has no Ukrainian
- Tune `GATE_THRESHOLD`, `KEYFRAME_FPS`, `MAX_KEYFRAMES` and `sample_keyframes(diff_threshold=)` from benchmark results, not by guess

## Verification

- `uv run python -m cli.recipe_bench check-models` (PC reachable, every model served)
- `uv run python -m cli.recipe_parser DcqUwgqugH2 --pipeline asr-ocr-qwen27b --force-av`
- `uv run python -m cli.recipe_bench prepare` → `check-models` → `run` (details in `cli/AGENTS.md`)

## Child DOX Index

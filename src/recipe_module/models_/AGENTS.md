# src/recipe_parser/models DOX

## Purpose

- Access the parser models that llama-swap serves on the GPU PC: which models exist, the HTTP client, and the role wrappers that every stage calls

## Ownership

- `registry.py` — `ParserRole`, `ParserModelsEnum` and `PARSER_MODEL_CONFIG` (`ParserModelSpec`: role, `swap_id`, repo, `omni` = takes images + audio in one chat), plus `models_for(role)`. Enum values are stable slugs, used in cache paths, CLI flags, `pipeline-configs.yaml` and benchmark output
- `llama_swap.py` — the stdlib HTTP client: `served_models`, `chat` (greedy, `enable_thinking=False`), `image_part`, `audio_part`, `wav_bytes`, `transcribe` (multipart `/v1/audio/transcriptions`), `unload_all`, `NETWORK_ERRORS`
- `roles.py` — the `ParserModel` lifecycle (`check`/`load`/`unload`, usable as a context manager), the role wrappers `Transcriber` (ASR), `FrameReader` (OCR) and `TextGenerator` (SLM), plus `build_model` and `restrict_language`

## Local Contracts

- A new model is a llama-swap entry in the PC's `~/Work/llama/config.yaml` plus an enum member and spec here (`swap_id` = that llama-swap ID; import fails if a member has no spec). Quant, context, mmproj and `--n-cpu-moe` live in the PC config only
- Lifecycle: `load()` sends a tiny warm-up (a 1-token chat, or 1 s of silence for ASR) so that llama-swap swaps the model in. That time accumulates in `load_seconds`, never in stage time. Callers must call `load()` at the start of every stage, because llama-swap holds one model at a time and an earlier stage may have swapped it out
- `check()` verifies that `/v1/models` serves `swap_id`. `unload()` POSTs `/api/models/unload`; it is best effort, since `ttl: 600` unloads the model anyway
- ASR is whisper.cpp `whisper-server` behind llama-swap: 16 kHz mono WAV, `language=auto`, `verbose_json`. If the most likely language (`language_probabilities`) is neither `en` nor `uk`, the audio is transcribed again as whichever of the two is likelier
- OCR sends one keyframe per request, as a base64 JPEG `image_url` part with `OCR_PROMPT`

## Work Guidance

- Qwen3-ASR is excluded because it has no Ukrainian
- When you add or review a model, record it in `docs/models-benchmarks.md`. The PC side is in `docs/remote-slm-setup.md`

## Verification

- `uv run python -m cli.recipe_bench check-models` (PC reachable, every model served)

## Child DOX Index

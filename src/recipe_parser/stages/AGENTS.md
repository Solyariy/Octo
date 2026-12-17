# src/recipe_parser/stages DOX

## Purpose

- Provide the stage functions that pipelines and the benchmark compose. Each one takes an already-built role model, so the caller decides which model runs when

## Ownership

- `slm.py` — `run_slm` (JSON retries; `MAX_JSON_ATTEMPTS`, `SLM_MAX_NEW_TOKENS`), `parse_caption` (caption gate, then `run_slm`), `combine` (caption + transcript + OCR lines) and `single_pass` (caption + media parts)
- `media.py` — `transcribe_video` (ASR), `read_screen` + `dedupe_lines` (keyframe OCR) and `media_parts` (keyframes and audio clips as chat content parts for `single_pass`), with the sampling constants `KEYFRAME_FPS`, `MAX_KEYFRAMES`, `SINGLE_PASS_MAX_FRAMES`, `AUDIO_CLIP_SECONDS` and `MIN_CLIP_SECONDS`

## Local Contracts

- Each model stage calls `load()` on its role model first and times only the work that follows, so a llama-swap swap lands in `load_seconds`. Media stages return `(output, seconds)`; SLM stages return an `SlmRun` with `seconds`
- Every SLM stage goes through `run_slm`: up to `MAX_JSON_ATTEMPTS` (3) tries, with each failure appended as an `Attempt` and fed back through the retry prompt
- OCR: keyframes come from `sample_keyframes` (`KEYFRAME_FPS`, at most `MAX_KEYFRAMES`), one request per frame. Lines are deduplicated ignoring case and whitespace, keeping first-seen order
- Single pass: at most `SINGLE_PASS_MAX_FRAMES` (24) keyframes as `image_url` parts, and the audio as WAV `input_audio` clips of at most `AUDIO_CLIP_SECONDS` (30 s, Gemma 4's per-clip limit). Clips shorter than `MIN_CLIP_SECONDS` are dropped
- No flow logic: what runs, and in which order, belongs to `pipelines/` and `bench/`

## Work Guidance

- Tune `KEYFRAME_FPS`, `MAX_KEYFRAMES`, `SINGLE_PASS_MAX_FRAMES` and `sample_keyframes(diff_threshold=)` from benchmark results, not by guess

## Verification

- `uv run python -m cli.recipe_parser DcqUwgqugH2 --pipeline asr-ocr-qwen27b --force-av` runs every `asr-ocr-slm` stage (needs the PC)

## Child DOX Index

# Model Benchmarks: ASR, OCR and SLM

*Updated: 2026-11-26. This file is the record of every model tested for the recipe parser. Project status and next steps are in `docs/current-state.md`. Inkling patching details are in `docs/inkling-gguf-fix.md` and `docs/inkling-model-summary.md`. The `hf-*`, `mlx-*` and `gguf-*` slugs below belong to local backends that were removed on 2026-11-26, when the parser became remote only; current slugs are in `ParserModelsEnum` (`src/recipe_parser/models/registry.py`) and `docs/remote-slm-setup.md`.*

## Setup

- **Test set:** the 4 reels in `seeds/seed_urls_recipies.txt` (hot chocolate in Ukrainian, legume tofu, garlic-knot sliders, and the five-dish Ukrainian stress reel `Dfkc1b-ofqG`), plus `temp/instagram/test.mp4` for some ASR and OCR checks.
- **Hardware:**
  - **PC:** RTX 4060 Ti 16 GB. Every GGUF and CUDA result comes from this machine.
  - **Mac:** Apple M5 with 24 GB. Every MLX and MPS result comes from this machine.
- **Settings:** `temperature=0`, thinking off, at most 3 JSON attempts. Quality was reviewed by hand. No LLM-judge scores exist yet.
- **Raw data:** run folders are in `temp/recipes/runs/` and the per-model ASR and OCR caches are in `temp/recipes/cache/{asr,ocr}/<slug>/`.

## ASR (speech to text)

The language is restricted to `en` and `uk`. Times are seconds per reel, averaged over the 4 reels.

| Slug | Repo | Device | Mean time | Notes |
|---|---|---|---|---|
| `hf-whisper-large-v3-turbo` | `openai/whisper-large-v3-turbo` | CUDA | **1.3 s** | **The default in every benchmark pipeline** |
| `hf-whisper-large-v3-turbo` | same | MPS | 2.9 s | Ukrainian slips: "притурно", "дабл-тізбургер" |
| `mlx-whisper-large-v3-turbo` | `mlx-community/whisper-large-v3-turbo` | MLX | 2.5 s | Ukrainian close to correct. On `test.mp4`, which has almost no speech, it invented text |
| `mlx-whisper-large-v3` | `mlx-community/whisper-large-v3-mlx` | MLX | 8.2 s | The most accurate Ukrainian ("приторно", "чізбургер") and proper punctuation, but about 3x slower |

**Excluded:** Qwen3-ASR, because it has no Ukrainian.

## OCR (keyframe text)

| Slug | Repo | Device | Time | Notes |
|---|---|---|---|---|
| `hf-qwen3.5-2b-ocr` | `Qwen/Qwen3.5-2B` | CUDA | **28 s / reel** | **The default.** Readable, but its mistakes look plausible: it can turn Ukrainian into Russian, invent text, and leak template text (`none`, `N/A`, `assistant<think>`) |
| `hf-qwen3.5-2b-ocr` | same | MPS | 115 s on `test.mp4` | |
| `qwen3.5-2b-q8-ocr` | `unsloth/Qwen3.5-2B-GGUF` (Q8_0 + F16 mmproj) | CUDA, llama-swap | 8.3 s on `DcqUwgqugH2` | **Current remote default.** 14 lines; still emits a `no text` filler. Not yet run on the 4 reels |
| `qwen3-vl-4b-q8-ocr` (removed) | `Qwen/Qwen3-VL-4B-Instruct-GGUF` (Q8_0) | CUDA, llama-swap | 15.9 s on `DcqUwgqugH2`, 39.5 s on `Dfkc1b-ofqG` | Briefly the remote OCR. Kept Ukrainian, but adds "There is no text visible in this video frame.". Replaced by Qwen3.5-2B |
| `hf-paddleocr-vl-1.5` | `PaddlePaddle/PaddleOCR-VL-1.5` | CUDA | 238 s / reel | About 8x slower than Qwen3.5-2B and less readable. Dropped |
| `hf-paddleocr-vl-1.5` | same | MPS | 2,701 s on `test.mp4`, 734 s on the stress reel | Too slow to use |
| `mlx-paddleocr-vl-1.5-8bit` | `mlx-community/PaddleOCR-VL-1.5-8bit` | MLX | **36 s** on `test.mp4` | Same text as the HF version, about 75x faster on the Mac |
| `mlx-qwen3.5-4b-4bit-ocr` | `mlx-community/Qwen3.5-4B-MLX-4bit` | MLX | 60 s on `test.mp4` | Garbled words such as "MITHKING ESSENTIALS" |

The MLX OCR models have only been run on `test.mp4`, not on the 4 benchmark reels.

## SLM (text to recipe JSON)

All results are from benchmark run `20261116T220913Z` on CUDA. Every pipeline used ASR `hf-whisper-large-v3-turbo` and OCR `hf-qwen3.5-2b-ocr`. Inkling was run separately on 2026-11-21 with `reasoning_effort: low`. Columns:
- **Reel mean:** the full pipeline time, including ASR and OCR.
- **SLM call:** the mean time of one combine call.
- **Model time:** total SLM time per reel, including retries.

Rows are ordered from fastest to slowest model time.

| Slug | Quant | VRAM | Reel mean | SLM call | Model time | Single-recipe reels | Five-dish reel |
|---|---|---|---|---|---|---|---|
| `gguf-gemma-4-26b-a4b-qat-q4` | QAT Q4_0 | 15.6 GB | **25.5 s** | 7.4 s | **9.6 s** | Good, but loses small details. Had 1 JSON error (prose answer), fixed by the retry | Empty |
| `gguf-qwen3.5-35b-a3b-q4kxl` | UD-Q4_K_XL, `--n-cpu-moe 16` | 14.6 GB | 28.7 s | 11.7 s | 14.7 s | Good, but misses the starch tip | Empty |
| `gguf-gemma-4-12b-qat-q4` | QAT Q4_0 | 8.9 GB | 34.3 s | 17.2 s | 22.6 s | Good, but merges some steps | Empty |
| `hf-qwen3.5-4b` | bf16 | — | 38.9 s | 20.6 s | 25.0 s | No ingredients on the tofu reel | Invents ingredients from OCR noise |
| Inkling 2 Mini, patched | UD-Q3_K_XL | 15.6 GB | — | — | 27.6 s | Good, but less spice detail | Empty |
| Inkling 2 Mini, patched | UD-Q2_K_XL | 11.9 GB | — | — | 28.6 s | **Most detailed** | First dish only, but marked complete |
| `hf-gemma-4-e4b` | bf16, per-layer embedding table on CPU | ~10 GB | 44.1 s | 26.3 s | 33.2 s | Mistranslates and copies the speech | First dish only |
| `gguf-qwen3.5-9b-q8` | Q8_0 | 9.3 GB | 51.4 s | 34.1 s | 39.5 s | Invents quantities from a measuring jug | All dishes, some wrong ingredients |
| `gguf-qwen3.5-27b-q3kxl` | UD-Q3_K_XL | 15.3 GB | 61.1 s | 41.4 s | 51.4 s | **Best** | **The only fully correct result** |

**Not yet re-tested:** the MLX SLMs `mlx-qwen3.5-9b-4bit` and `mlx-gemma-4-e4b-4bit` have not been run since the prompt and schema fix. Their pipelines are `mlx-qwen9b` and `mlx-gemma`.

**Notes on these results:**
- Inkling needs `reasoning_effort: low`. That setting gave 5/5 valid JSON at 45 tok/s, against 4/5 at the default effort.
- `hf-qwen3.5-4b` timings are pessimistic: the fast kernels `flash-linear-attention` and `causal_conv1d` were not installed.
- The earlier pipeline `hf-qwen` used Qwen3.5-4B with PaddleOCR (run `20261116T210634Z`). It took 116 s per reel, and almost all of that time was PaddleOCR.

## Recommendations

- **ASR:** `hf-whisper-large-v3-turbo` on CUDA. On the Mac, `mlx-whisper-large-v3` gives the best Ukrainian if 8 s per reel is acceptable.
- **OCR:** Qwen3.5-2B on CUDA, after cleaning up its output. On the Mac, `mlx-paddleocr-vl-1.5-8bit`.
- **SLM quality:** Qwen3.5-27B UD-Q3_K_XL.
- **SLM speed:** Gemma 4 26B-A4B QAT. A possible flow (not yet tested) is to run Gemma 26B first, then retry empty or incomplete results with Qwen3.5-27B.
- **Drop:** PaddleOCR-VL on HF, Qwen3.5-9B Q8, Qwen3.5-4B bf16 and Gemma 4 E4B bf16.

## Reviewed, not tested

| Model | Verdict |
|---|---|
| `v-rusu/recipe-extractor` (LoRA on Gemma 3 270M, MIT, [blog post](https://vladr.com/blog/posts/finetuning-gemma3-to-extract-recipes/)) | **Not a fit as a pipeline model.** It handles English only, outputs schema.org JSON-LD instead of our `Recipe`, and was trained on synthetic blog text rather than transcripts or OCR. It also invents missing ingredients and steps, which would skip the audio/video fallback, and it can't handle multi-recipe posts. The only possible use is a fast stage for English captions, which would need a standalone test first |
| `burpi/Cooking-Qwen-Merged` (Qwen3-0.6B + merged LoRA on q/v only, 0.19% of weights, fp32 2.4 GB, license unverified) | **Not a fit.** It is a cooking Q&A chatbot, not an extractor: it was trained on about 4.3k synthetic Gemini answers to questions about clean recipe-dataset text, with no JSON output, transcripts, OCR or Ukrainian. Its only reported metric is eval loss (1.41), and there is no comparison with base Qwen3-0.6B. A 0.6B model sits far below the 4B-27B models that already struggle on our reels |
| `HumanjavaEnterprises/Qwen3-8B-Cooking-Assistant-GGUF` (Qwen3-8B, SFT + DPO LoRAs merged, Apache-2.0; Q4_K_M 5.0 GB / Q6_K 6.7 GB / Q8_0 8.7 GB; thinking off) | **Weak fit, optional test only.** It is a well-evaluated cooking Q&A model: given a recipe, 94.8% correct vs 83.1% for base Qwen3-8B, and with no recipe it invents details in 2.7% of cases vs 25.8% (682 held-out questions, 4 open judges). But it was trained on clean cookbook text, not transcripts or OCR, with no JSON output and no Ukrainian (26 languages, `uk` not among them). Its "ask instead of guessing" training may make it reply with a question to messy input instead of extracting. It is built on Qwen3, not Qwen3.5, and is close in size to `gguf-qwen3.5-9b-q8`, which we already dropped. Its low invention rate is the only reason to try it: one run of the 4 benchmark reels with Q6_K and a `json_schema` constraint would settle it |
| `utter-project/TowerVideo-2B` / `TowerVideo-9B` (LLaVA-OneVision: Tower-Plus LLM + SigLIP2, 3.0B / 9.7B, Oct 2025, **CC BY-NC-SA 4.0**) | **Drop.** The license is non-commercial. It has an 8k context and the example samples 8 frames, it takes no audio, and its training mix has little OCR data (about 46k document and text VQA samples out of 6.3M). Its strengths are multilingual translation and cultural benchmarks, which our SLM stage already covers. Ukrainian is in its training languages, but that is not enough to make up for the rest |
| `Qwen/Qwen3-VL-4B-Instruct` / `Qwen3-VL-8B-Instruct` (4.4B / 8.8B, Apache-2.0, Oct 2025, video input, 256k context, OCR in 32 languages) | **Low priority.** They are the generation before Qwen3.5, which is natively multimodal and is already our OCR family (`hf-qwen3.5-2b-ocr`). For a bigger OCR model, try Qwen3.5-4B on CUDA first; it has only been run as MLX 4-bit. The one new idea is a single-call path: keyframes + transcript + caption go to one VLM that returns the `Recipe`, replacing the separate OCR and combine stages and possibly cutting t. If that is tested, Qwen3.5 should still be the first candidate, with Qwen3-VL-8B (fits the PC at Q8 with mmproj) as the comparison |
| `gemma3-4b` (Gemma 3 4B IT Q4_K_M, in the PC's llama-swap config) | Loads and answers prompts. Not yet run on recipes |

## Limits

- Results cover 4 reels, so they are a strong signal, not proof. The only reel with Ukrainian speech is the stress reel.
- Only one quant per model was tested, except for Inkling.
- Inkling ran on a newer llama.cpp build than the other GGUF models.
- "Marked complete" means at least 3 ingredients and 1 step. It doesn't measure correctness.

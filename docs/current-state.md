# Current State: Recipe Parser and GPU PC

*Updated: 2026-11-21. Module contracts live in `src/recipe_parser/AGENTS.md`, CLI usage in `cli/AGENTS.md`, and PC commands in the global `ssh-pc` skill.*

## 1. Status

| Area | State |
|---|---|
| Recipe parser | Committed (`b8db799`). Runs from the CLI only, not wired into the API or `OmniPipeline` |
| Benchmark results | Stored on the Mac in `temp/recipes/runs/`. Valid runs: `20261116T210634Z`, `20261116T220913Z`. Ignore `20261116T202411Z` (validation bug, mostly empty recipes) |
| MLX pipelines | `mlx-qwen9b` and `mlx-gemma` exist, but have not been run since the prompt and schema fix |
| GPU PC | Runs local models through llama-swap. **Octo is no longer installed there** |
| Recipe model choice | Recommended below, not yet wired into a production path |

## 2. GPU PC

- Ubuntu, RTX 4060 Ti 16 GB, 12 threads, 30 GB RAM, about 307 GB free. Reached from the Mac with `ssh pc` (`192.168.31.49`, DHCP).
- llama.cpp is a CUDA build in `~/Work/llama.cpp` (commit `afe77e18f`, 2026-11-21). Only the `llama-server` target was rebuilt, so other tools in `build/bin` are older. The previous binaries are in `~/Work/llama.cpp-bin-7d7f02875`. llama-swap (v271) and `hf` (2.4.0) are Homebrew installs.
- Inkling 2 Mini GGUFs (`unsloth/Inkling-2-Mini-GGUF`: Q2_K_XL, IQ3_XXS, Q3_K_XL) are downloaded but do not load on this build: they use an older loop-model layout (`inkling2` architecture, `num_loops`, `loop.core_start`). A converted Q2_K_XL at `~/Work/llama/patched/Inkling-2-Mini-UD-Q2_K_XL-loop.gguf` works well with `reasoning_effort: low` (about 45 tok/s, 11.9 GB VRAM). A converted Q3_K_XL in the same folder (about 41-44 tok/s, 15.6 GB VRAM) showed no clear recipe-quality gain, so prefer Q2_K_XL. Neither is in the llama-swap config yet. The fix is in `docs/inkling-gguf-fix.md`, and results and model comparison are in `docs/inkling-model-summary.md`.
- llama-swap config is `~/Work/llama/config.yaml`. It is started on demand, bound to `127.0.0.1:8080`, and has no boot service.
- Models are in `~/.cache/huggingface/hub`. Each config entry below loaded and answered a test prompt on the current build on 2026-11-22.

| llama-swap ID | Model | VRAM in use |
|---|---|---|
| `gemma3-4b` | Gemma 3 4B IT, Q4_K_M, vision | 4.7 GB |
| `gemma4-12b` | Gemma 4 12B IT QAT, Q4_0 | 8.9 GB |
| `gemma4-26b` | Gemma 4 26B A4B IT QAT, Q4_0 | 15.6 GB |
| `qwen35-9b` (alias `gpt-4o-mini`) | Qwen3.5 9B, Q8_0 | 9.3 GB |
| `qwen35-27b` | Qwen3.5 27B, UD-Q3_K_XL | 15.3 GB |
| `qwen35-35b` | Qwen3.5 35B A3B, UD-Q4_K_XL, `--n-cpu-moe 16` | 14.6 GB |

VRAM is whole-GPU usage after a very short prompt, including about 0.3 GB of baseline use. About 13.5 GB of weights fits fully on the GPU with a 16k context. Larger models must be MoE and use `--n-cpu-moe`.

**To run Octo benchmarks on the PC again:** sync the repo, run `uv sync`, and restore the models. Octo reads weights from `<repo>/models`, so it will not find the GGUFs in the PC's Hugging Face cache by default. Gemma 4 E4B, Whisper large-v3-turbo, PaddleOCR-VL, and Qwen3.5 2B and 4B were deleted from the PC and need re-downloading there.

## 3. Benchmark

The test set is the 4 reels in `../seeds/seed_urls_recipies.txt`:

| Shortcode | Content | Recipe source |
|---|---|---|
| `Ddot2x-IGIO` | Hot chocolate, Ukrainian | Description |
| `DcqUwgqugH2` | "Any legume into tofu", English | Speech |
| `DflKar5OotU` | Garlic-knot sliders, English | Speech |
| `Dfkc1b-ofqG` | Five dishes, Ukrainian | Speech and on-screen list |

`Dfkc1b-ofqG` is a **deliberate stress test**. Empty or odd output there is acceptable and is the behaviour being observed.

### SLM results

From run `20261116T220913Z` on CUDA. Every pipeline used the same ASR (`hf-whisper-large-v3-turbo`) and OCR (`hf-qwen3.5-2b-ocr`).

| Pipeline | Reel mean | SLM call | Single-recipe reels | Five-dish reel |
|---|---|---|---|---|
| `gguf-gemma26b` | **25.5 s** | 7.4 s | Good, with small detail loss | Empty |
| `gguf-qwen35b` | 28.7 s | 11.7 s | Good, misses the starch tip | Empty |
| `gguf-gemma12b` | 34.3 s | 17.2 s | Good | Empty |
| `hf-qwen-q2ocr` (4B) | 38.9 s | 20.6 s | No ingredients on tofu | Invents ingredients from OCR noise |
| `hf-gemma` (E4B) | 44.1 s | 26.3 s | Mistranslation, copies speech | First dish only |
| `gguf-qwen9b` | 51.4 s | 34.1 s | Invents quantities from a measuring jug | All dishes, some wrong ingredients |
| `gguf-qwen27b` | 61.1 s | 41.4 s | **Best** | **Only fully correct result** |

Only `gguf-gemma26b` had a JSON error, a prose answer that the retry fixed. ASR takes 1.3 s per reel. OCR takes 28 s per reel with Qwen3.5-2B and 238 s with PaddleOCR-VL 1.5.

### Recommendations

- **Quality:** Qwen3.5-27B UD-Q3_K_XL.
- **Speed:** Gemma 4 26B-A4B QAT, nearly equal on single-recipe reels.
- **Drop:** Qwen3.5-9B Q8, Qwen3.5-4B bf16 and Gemma E4B bf16.
- **OCR:** Qwen3.5-2B, with the clean-up in section 5. It is far faster and more readable than Paddle, but its errors look plausible: it can turn Ukrainian into Russian and invent text.

### Limits of these results

- Quality was reviewed by hand on 4 reels. This is a strong signal, not proof, and no LLM-judge scores exist yet.
- The only Ukrainian-speech reel is the stress reel, so Ukrainian translation is barely tested.
- One quant per model was tested, with `temperature=0` and thinking off.
- hf-qwen timings are pessimistic because the fast kernels (`flash-linear-attention`, `causal_conv1d`) were not installed.

## 4. Gotchas

- An empty-but-valid recipe counts as incomplete, so a reel with a full description can still fall through to the audio/video path. When `path` looks wrong, check the raw output first.
- Gemma 26B-A4B sometimes answers in prose instead of JSON. The retry handles it.
- On CUDA, Gemma 4 E4B bf16 only fits with its per-layer embedding table on CPU (`cpu_modules`, already in its spec).
- `results.jsonl` is compact JSONL as written. An IDE can reformat it, so check the line count before parsing.
- In SSH wait loops, `pgrep -f` can match its own command line. Anchor the pattern or use `pgrep -x`.

## 5. Next steps

- [ ] Score `temp/recipes/runs/20261116T220913Z/judge/*.md` with an LLM judge.
- [ ] Add more reels, especially Ukrainian speech and on-screen-only recipes. Keep `Dfkc1b-ofqG` as the stress reel.
- [ ] Clean up Qwen3.5-2B OCR: strip template leaks and fillers (`none`, `N/A`, `no text`, `user`, `assistant<think>`) and tell it to keep the source language.
- [ ] Re-run the MLX pipelines on the Mac with the fixed prompt.
- [ ] Tune `GATE_THRESHOLD`, `KEYFRAME_FPS`, `MAX_KEYFRAMES` and the keyframe difference threshold from results.
- [ ] Wire the chosen pipeline into the API or `OmniPipeline`.
- [ ] Optional: try Qwen3.5-27B IQ4_XS, and a lower `--n-cpu-moe` for the 35B-A3B.
- [ ] Optional PC setup: use the `.local` hostname in `~/.ssh/config`, disable idle suspend on AC power, add a llama-swap service, add an SSH key passphrase, and disable SSH password login.

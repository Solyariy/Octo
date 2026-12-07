# Current State: Recipe Parser and GPU PC

*Updated: 2026-12-03. Module contracts live in `src/recipe_parser/AGENTS.md`, CLI usage in `cli/AGENTS.md`, and PC commands in the global `ssh-pc` skill.*

## 1. Status

| Area | State |
|---|---|
| Recipe parser | Remote only: every model (Whisper ASR, Qwen3.5-2B OCR, SLM) runs on the PC's llama-swap; the Mac only scrapes and sends requests. Pipelines live in `src/recipe_parser/pipelines/` (`asr-ocr-*`, plus `single-pass` on the omni `gemma4-12b` via `make run name=single`, not yet run; ASR + SLM pipeline planned). Runs from the CLI and over HTTP: `/api/recipes` queues jobs that a single worker parses and delivers by webhook to the caller (the DRF recipe app); contract in `recipe-api.md`. Not used by `OmniPipeline` |
| Benchmark results | Stored on the Mac in `temp/recipes/runs/`. Valid runs: `20261116T210634Z`, `20261116T220913Z` (old local-backend pipelines, removed since). Ignore `20261116T202411Z` (validation bug, mostly empty recipes). No benchmark run of the remote-only `asr-ocr-*` pipelines yet |
| GPU PC | Serves every parser model through llama-swap at `http://192.168.31.49:8080` (LAN). **Octo is not installed there** |
| Recipe model choice | Recommended below, not yet wired into a production path |

## 2. GPU PC

- Ubuntu, RTX 4060 Ti 16 GB, 12 threads, 30 GB RAM, about 307 GB free. Reached from the Mac with `ssh pc` (`192.168.31.49`, DHCP).
- llama.cpp is a CUDA build in `~/Work/llama.cpp` (commit `afe77e18f`, 2026-11-21). Only the `llama-server` target was rebuilt, so other tools in `build/bin` are older. The previous binaries are in `~/Work/llama.cpp-bin-7d7f02875`. llama-swap (v271) and `hf` (2.4.0) are Homebrew installs.
- Inkling 2 Mini GGUFs (`unsloth/Inkling-2-Mini-GGUF`: Q2_K_XL, IQ3_XXS, Q3_K_XL) are downloaded but do not load on this build: they use an older loop-model layout (`inkling2` architecture, `num_loops`, `loop.core_start`). A converted Q2_K_XL at `~/Work/llama/patched/Inkling-2-Mini-UD-Q2_K_XL-loop.gguf` works well with `reasoning_effort: low` (about 45 tok/s, 11.9 GB VRAM). A converted Q3_K_XL in the same folder (about 41-44 tok/s, 15.6 GB VRAM) showed no clear recipe-quality gain, so prefer Q2_K_XL. Neither is in the llama-swap config yet. The fix is in `docs/inkling-gguf-fix.md`, and results and model comparison are in `docs/inkling-model-summary.md`.
- llama-swap config is `~/Work/llama/config.yaml`. It runs as the systemd service `llama-swap` (unit source `~/Work/llama/llama-swap.service`, installed by `sudo ~/Work/llama/install-service.sh`) on `0.0.0.0:8080`; ufw allows 8080 from `192.168.31.0/24` only (no auth, never port-forward it), and sleep/suspend targets are masked. Octo reaches it via `LLAMA_SWAP_URL`; full setup and usage in `docs/remote-slm-setup.md`. Restart after config edits: `sudo systemctl restart llama-swap`; logs: `journalctl -u llama-swap -f`.
- Models are in `~/.cache/huggingface/hub`. Each config entry below loaded and answered a test prompt on the current build on 2026-11-22.

| llama-swap ID | Model | VRAM in use |
|---|---|---|
| `gemma3-4b` | Gemma 3 4B IT, Q4_K_M, vision | 4.7 GB |
| `gemma4-12b` | Gemma 4 12B IT QAT, Q4_0 + mmproj (images + audio), ctx 32768 (mmproj added 2026-11-27, not yet load-tested) | 8.9 GB (text-only, before mmproj) |
| `gemma4-26b` | Gemma 4 26B A4B IT QAT, Q4_0 | 15.6 GB |
| `qwen35-9b` (alias `gpt-4o-mini`) | Qwen3.5 9B, Q8_0 | 9.3 GB |
| `qwen35-27b` | Qwen3.5 27B, UD-Q3_K_XL | 15.3 GB |
| `qwen35-35b` | Qwen3.5 35B A3B, UD-Q4_K_XL, `--n-cpu-moe 16` | 14.6 GB |
| `qwen35-2b` | Qwen3.5 2B, Q8_0 + F16 mmproj, vision; the parser's OCR model (added 2026-11-26) | 3.4 GB |
| `qwen3vl-4b` | Qwen3-VL 4B Instruct, Q8_0 + F16 mmproj, vision; not used by the parser (added 2026-11-26) | 8.1 GB |
| `qwen3vl-8b` | Qwen3-VL 8B Instruct, Q8_0 + F16 mmproj, vision; not used by the parser (added 2026-11-26) | 12.1 GB |
| `whisper-turbo` | Whisper large-v3-turbo, whisper.cpp `whisper-server` (CUDA build in `~/Work/whisper.cpp`), ASR (added 2026-11-26) | — |

VRAM is whole-GPU usage after a very short prompt, including about 0.3 GB of baseline use. About 13.5 GB of weights fits fully on the GPU with a 16k context. Larger models must be MoE and use `--n-cpu-moe`.

Octo never runs on the PC: benchmarks run from the Mac and call llama-swap (`docs/remote-slm-setup.md`).

## 3. Benchmark

The test set is the 4 reels in `../seeds/seed_urls_recipies.txt`:

| Shortcode | Content | Recipe source |
|---|---|---|
| `Ddot2x-IGIO` | Hot chocolate, Ukrainian | Description |
| `DcqUwgqugH2` | "Any legume into tofu", English | Speech |
| `DflKar5OotU` | Garlic-knot sliders, English | Speech |
| `Dfkc1b-ofqG` | Five dishes, Ukrainian | Speech and on-screen list |

`Dfkc1b-ofqG` is a **deliberate stress test**. Empty or odd output there is acceptable and is the behaviour being observed.

### Results

Per-model ASR, OCR and SLM results, recommendations and limits are in `docs/models-benchmarks.md`. In short: Qwen3.5-27B UD-Q3_K_XL gives the best quality and Gemma 4 26B-A4B QAT is the fastest. Those results came from the removed local backends (HF Whisper, Qwen3.5-2B bf16 OCR); the remote-only pipelines use whisper.cpp Whisper large-v3-turbo and Qwen3.5-2B Q8_0 OCR and still need a benchmark run.

## 4. Gotchas

- An empty-but-valid recipe counts as incomplete, so a reel with a full description can still fall through to the audio/video path. When `path` looks wrong, check the raw output first.
- Gemma 26B-A4B sometimes answers in prose instead of JSON. The retry handles it.
- `results.jsonl` is compact JSONL as written. An IDE can reformat it, so check the line count before parsing.
- In SSH wait loops, `pgrep -f` can match its own command line. Anchor the pattern or use `pgrep -x`.

## 5. Next steps

- [ ] Score `temp/recipes/runs/20261116T220913Z/judge/*.md` with an LLM judge.
- [ ] Add more reels, especially Ukrainian speech and on-screen-only recipes. Keep `Dfkc1b-ofqG` as the stress reel.
- [ ] Benchmark the remote `asr-ocr-*` pipelines (`cli.recipe_bench run`) and compare with the old local runs.
- [ ] Clean up OCR output: drop fillers such as "There is no text visible in this video frame.", `none`, `N/A`.
- [ ] Build the planned pipelines in `src/recipe_parser/pipelines/`: ASR + SLM (no OCR), and a single visual model (Qwen3.5 on keyframes + caption; Qwen3-VL-8B as the comparison).
- [ ] Tune `GATE_THRESHOLD`, `KEYFRAME_FPS`, `MAX_KEYFRAMES` and the keyframe difference threshold from results.
- [x] Expose the pipelines over the API (`/api/recipes`, webhook delivery; 2026-12-03). Not yet run end to end against Postgres and the PC.
- [ ] Implement the webhook receiver in the DRF app (`recipe-api.md` has a snippet).
- [ ] Optional: try Qwen3.5-27B IQ4_XS, and a lower `--n-cpu-moe` for the 35B-A3B.
- [ ] Reserve `192.168.31.49` for the PC in the router's DHCP settings (`LLAMA_SWAP_URL` and `~/.ssh/config` depend on it; its mDNS name resolves only to IPv6 link-local).
- [ ] Optional PC setup: add an SSH key passphrase and disable SSH password login.

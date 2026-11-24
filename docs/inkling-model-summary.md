# Inkling 2 Mini: Model Summary

*Updated: 2026-11-22. Patch steps are in `docs/inkling-gguf-fix.md`. The wider benchmark is in `docs/current-state.md`.*

## Recommendation

- **Best Inkling quant:** Q2_K_XL with `reasoning_effort: low`.
- **Best overall quality:** Qwen3.5-27B UD-Q3_K_XL. It is the only model that extracted all five dishes from the stress reel.
- **Best speed:** Gemma 4 26B-A4B QAT. It is about 3x faster than Inkling and good on single-recipe reels.
- **Suggested production flow (untested):** run Gemma 26B first, then retry empty or incomplete results with Qwen3.5-27B.
- **Inkling's role:** a strong candidate, with the most detailed single-recipe output. Do not make it the default while it depends on a patched GGUF and can return one dish from a multi-dish reel while marking it complete.

## Status

| Quant | State | File on the PC |
|---|---|---|
| Q2_K_XL | Patched, tested on recipes, **preferred** | `~/Work/llama/patched/Inkling-2-Mini-UD-Q2_K_XL-loop.gguf` |
| Q3_K_XL | Patched, tested on recipes | `~/Work/llama/patched/Inkling-2-Mini-UD-Q3_K_XL-loop.gguf` |
| IQ3_XXS | Downloaded, not patched or tested | Hugging Face cache |

Both patched models need llama.cpp `afe77e18f` or newer. They are not in the llama-swap config yet.

## Inkling results

All runs used 5 cached reels, `temperature=0`, and a 2,048-token limit. Average time is model time per reel, including retries.

| Run | Valid JSON | Marked complete | JSON failures | Avg time | Speed | VRAM |
|---|---|---|---|---|---|---|
| Q2_K_XL, default effort (0.9) | 4/5 | 2 | 7 | 91.7 s | 46 tok/s | 11.9 GB |
| Q2_K_XL, `none` | 4/5 | 2 | 4 | 62.7 s | 45 tok/s | 11.9 GB |
| **Q2_K_XL, `low`** | **5/5** | **4** | **1** | **41.5 s** | **45 tok/s** | **11.9 GB** |
| Q3_K_XL, `low` | 5/5 | 3 | 2 | 53.0 s | 41 tok/s | 15.6 GB |

- The chat template defaults to effort 0.9 and ignores `enable_thinking: false`, so set `reasoning_effort` on every request.
- `none` still produces reasoning. `low` gave the best results.
- Use a limit of about 4,096 tokens. At 2,048, the longest reel can be cut off before the JSON ends.
- Q3_K_XL showed no clear quality gain over Q2_K_XL, and uses 3.7 GB more VRAM.

## Comparison with other models

These results cover the 4 benchmark reels. Inkling used `low`. The other models ran in benchmark `20261116T220913Z` on the older llama.cpp build with thinking off. Time includes every caption, combine and retry call.

| Model | Avg model time | JSON failures | Marked complete | Single-recipe quality | Five-dish reel |
|---|---|---|---|---|---|
| Gemma 4 26B-A4B | **9.6 s** | 1 | 2 | Good, loses the optional starch step | Empty |
| Qwen3.5-35B | 14.7 s | 0 | 2 | Good, less detail | Empty |
| Gemma 4 12B | 22.6 s | 0 | 2 | Good, merges some steps | Empty |
| Qwen3.5-4B (bf16) | 25.0 s | 0 | 2 | No ingredients on tofu | Invents ingredients from OCR noise |
| Inkling Q3_K_XL | 27.6 s | 0 | 2 | Good, less spice detail | Empty |
| **Inkling Q2_K_XL** | 28.6 s | 0 | 3 | **Most detailed** | First dish only |
| Gemma 4 E4B (bf16) | 33.2 s | 0 | 3 | Mistranslation, copies speech | First dish only |
| Qwen3.5-9B | 39.5 s | 0 | 3 | Invents quantities | All dishes, some wrong ingredients |
| **Qwen3.5-27B** | 51.4 s | 0 | 3 | Very good | **All five dishes, correct** |

"Marked complete" only means at least 3 ingredients and 1 step, so it does not measure correctness. The legume tofu reel names one ingredient, so a correct recipe for it is marked incomplete.

## Limits

- Quality was reviewed by hand on a few reels. No LLM-judge scores exist, and not every quantity was checked against the videos.
- Inkling ran on a newer llama.cpp build than the other models, so small speed differences may come from the build.
- There is no official reference output for the patched GGUFs. Their correctness is based on these tests.
- The only Ukrainian-speech reel is the five-dish stress reel.

## Result folders

- Q2_K_XL default: `temp/recipes/runs/20261121T230329Z-inkling2-q2kxl-loop/`
- Q2_K_XL `none`: `temp/recipes/runs/20261121T232020Z-inkling2-q2kxl-loop-effort-none/`
- Q2_K_XL `low`: `temp/recipes/runs/20261121T232535Z-inkling2-q2kxl-loop-effort-low/`
- Q3_K_XL `low`: `temp/recipes/runs/20261121T235453Z-inkling2-q3kxl-loop-effort-low/`
- Other models: `temp/recipes/runs/20261116T220913Z/`

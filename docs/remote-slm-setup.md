# Remote recipe parser: every model on the GPU PC's llama-swap

*Set up 2026-11-26. Code contracts live in `src/recipe_parser/AGENTS.md`; PC hardware and the full model list in `docs/current-state.md`.*

## 1. What it does

One command on the Mac parses an Instagram reel into an English recipe JSON. **No model runs on the Mac**: speech recognition (ASR), on-screen text (OCR) and the recipe SLM are all served by llama-swap on the PC.

```
Mac: scrape (or reuse temp/ cache) → decode audio (WAV) + sample keyframes (JPEG)
     → HTTP to llama-swap on the PC: Whisper (ASR), Qwen3.5-2B (OCR), SLM (recipe JSON)
     → ParseResult JSON saved on the Mac
```

- No SSH tunnel and no Octo checkout on the PC. The PC is a plain OpenAI-compatible model server.
- Crossing the network: 16 kHz WAV audio, JPEG keyframes, prompts and JSON. The video file stays on the Mac.
- llama-swap loads or swaps the model named in each request, one at a time.

```
┌──────────── Mac (Octo) ────────────┐       LAN, HTTP :8080        ┌────────── GPU PC ──────────┐
│ cli.recipe_parser / recipe_bench   │ /v1/audio/transcriptions ──▶ │ llama-swap (systemd)       │
│  ├ reels.store.prepare_reel (cache)│ /v1/chat/completions     ──▶ │  ├ whisper-server  (ASR)   │
│  ├ PyAV audio, keyframes           │ /v1/models, /api/models/…    │  └ llama-server    (OCR,SLM)│
│  └ pipelines/* → roles → llama_swap├──────────────────────────────┤ RTX 4060 Ti 16 GB          │
└────────────────────────────────────┘                              └────────────────────────────┘
```

## 2. PC setup (one-time)

Files on the PC, in `~/Work/llama/`:

| File | Role |
|---|---|
| `config.yaml` | llama-swap models, `ttl: 600`, ctx 16384. Upstream servers bind `127.0.0.1:${PORT}`; only llama-swap is exposed. Backup before edits: `config.yaml.bak` |
| `llama-swap.service` | systemd unit source (copied to `/etc/systemd/system/`) |
| `install-service.sh` | one-shot installer, run with sudo |

Models the parser uses (llama-swap IDs): `whisper-turbo` (ASR), `qwen35-2b` (OCR), `qwen35-9b`, `qwen35-27b`, `qwen35-35b`, `gemma4-12b`, `gemma4-26b` (SLM). `gemma4-12b` also has `--mmproj` (images + audio) and ctx 32768 for the `single-pass` pipeline.

### 2.1 llama-swap service

Unit (`/etc/systemd/system/llama-swap.service`):

```ini
[Unit]
Description=llama-swap model server
After=network-online.target
Wants=network-online.target

[Service]
User=oleksandr-skoromnov
Environment=HOME=/home/oleksandr-skoromnov
ExecStart=/home/linuxbrew/.linuxbrew/bin/llama-swap -config-dir /home/oleksandr-skoromnov/Work/llama -listen 0.0.0.0:8080
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`HOME` is required: `gemma3-4b` uses `-hf`, which resolves the HF cache from `$HOME`.

`install-service.sh` does:

1. installs the unit, kills any hand-started `llama-swap`, `systemctl daemon-reload`, `systemctl enable --now llama-swap` (starts now and at every boot, restarts on crash, no login needed);
2. `ufw allow from 192.168.31.0/24 to any port 8080 proto tcp` (LAN only; llama-swap has no auth, so never port-forward 8080 on the router);
3. `systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target` (a sleeping PC drops off the network; network requests do not count as activity). GNOME `sleep-inactive-ac-type` was already `nothing`.

Run sudo steps from a real terminal (the Claude Code `!` prefix has no TTY, so sudo cannot prompt):

```
ssh -t pc 'sudo ~/Work/llama/install-service.sh'
ssh -t pc 'sudo systemctl restart llama-swap'     # after any config.yaml edit
```

Still manual: **reserve `192.168.31.49` for the PC in the router's DHCP settings.** The mDNS name `oleksandr-skoromnov-b650m-d3hp.local` resolves on the Mac only to an IPv6 link-local address, so Octo and `~/.ssh/config` use the IPv4 address.

Undo: `sudo systemctl disable --now llama-swap`, `sudo ufw delete allow from 192.168.31.0/24 to any port 8080 proto tcp`, `sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target`.

### 2.2 Whisper (ASR) through whisper.cpp

llama-swap proxies `/v1/audio/transcriptions` to whisper.cpp's `whisper-server` like any other model.

```bash
cd ~/Work && git clone --depth 1 https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89 -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 10 --target whisper-server          # ~5 min; binary build/bin/whisper-server
hf download ggerganov/whisper.cpp ggml-large-v3-turbo.bin   # 1.6 GB, into ~/.cache/huggingface/hub
```

`config.yaml` entry:

```yaml
  "whisper-turbo":
    name: "Whisper large-v3-turbo (whisper.cpp, ASR)"
    cmd: |
      /home/oleksandr-skoromnov/Work/whisper.cpp/build/bin/whisper-server
      --host 127.0.0.1
      --port ${PORT}
      -m ${hub}/models--ggerganov--whisper.cpp/snapshots/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-large-v3-turbo.bin
      --inference-path /v1/audio/transcriptions
      -l auto
    ttl: 600
```

`--inference-path` makes whisper-server answer on the OpenAI path; its `/health` is what llama-swap polls. Validate with `llama-swap -config-dir ~/Work/llama -validate`, then restart the service.

### 2.3 Adding a model

1. Download one quant on the PC (`hf download <repo> --include "<file>"`, plus `*mmproj*` for vision models).
2. Add a `config.yaml` entry, validate, restart the service.
3. In Octo: a `ParserModelsEnum` member + `ParserModelSpec(role, swap_id, repo)` in `src/recipe_parser/models/registry.py`, and a `PIPELINES` entry in `src/recipe_parser/pipelines/__init__.py` if it should be a named pipeline.

## 3. Octo side (Mac)

| Piece | Where |
|---|---|
| `LLAMA_SWAP_URL` (default `http://192.168.31.49:8080`, override in `.env`) | `src/settings.py` |
| HTTP client: chat, vision `image_url` parts, WAV + multipart transcription, unload | `src/recipe_parser/models/llama_swap.py` |
| `Transcriber` / `FrameReader` / `TextGenerator` (warm-up, check, unload) | `src/recipe_parser/models/roles.py` |
| Model slugs → llama-swap IDs | `src/recipe_parser/models/registry.py` |
| Shared stage functions (SLM with JSON retries; ASR/OCR/single-pass media) | `src/recipe_parser/stages/{slm,media}.py` |
| Pipeline classes + registry | `src/recipe_parser/pipelines/` |
| Recipe schema, caption gate, prompts, JSON validation | `src/recipe_parser/recipe/` |
| Reel cache, benchmark, reports | `src/recipe_parser/reels/`, `src/recipe_parser/bench/` |

Models (`--asr/--ocr/--slm` values) → llama-swap IDs:

| Role | Octo slug | llama-swap ID |
|---|---|---|
| ASR | `whisper-large-v3-turbo` | `whisper-turbo` |
| OCR | `qwen3.5-2b-q8-ocr` | `qwen35-2b` |
| SLM | `qwen3.5-9b-q8` | `qwen35-9b` |
| SLM | `qwen3.5-27b-q3kxl` | `qwen35-27b` |
| SLM | `qwen3.5-35b-a3b-q4kxl` | `qwen35-35b` |
| SLM (omni) | `gemma-4-12b-qat-q4` | `gemma4-12b` |
| SLM | `gemma-4-26b-a4b-qat-q4` | `gemma4-26b` |

Pipelines (`--pipeline`, default `asr-ocr-qwen27b`):

| Kind | Names | Models |
|---|---|---|
| `asr-ocr-slm` | `asr-ocr-qwen9b`, `asr-ocr-qwen27b`, `asr-ocr-qwen35b`, `asr-ocr-gemma12b`, `asr-ocr-gemma26b` | `whisper-turbo` + `qwen35-2b` + the named SLM |
| `single-pass` | `pipeline-configs.yaml` only: `gemma12-single` (keywords `single`, `gemma12`), run with `make run name=single ...`; not in the benchmark | `gemma4-12b` alone: caption + ≤24 keyframes + 30 s audio clips in one request |
| planned | ASR + SLM (no OCR) | — |

Behaviour:

- Every pipeline is caption-first: if the description parses into a complete recipe, nothing else runs (`path="caption"`); otherwise the pipeline's media stages run (`path="av"`).
- `load()` sends a tiny warm-up so the llama-swap swap time goes to `load_seconds`, not stage time. Each stage warms its model, since llama-swap keeps only one loaded.
- ASR sends `language=auto`; if the most likely language is not English or Ukrainian, it re-transcribes as the likelier of the two.
- `unload()` POSTs `/api/models/unload` (best effort; `ttl` unloads after 10 min anyway).

## 4. Usage

Parse one reel (URL, shortcode, or cached reel):

```
uv run python -m cli.recipe_parser "<reel-url>" --out result.json                 # default asr-ocr-qwen27b
uv run python -m cli.recipe_parser Ddot2x-IGIO --pipeline asr-ocr-gemma26b       # faster SLM
uv run python -m cli.recipe_parser <reel> --force-av                              # audio+OCR even after a caption hit
uv run python -m cli.recipe_parser <reel> --ocr qwen3.5-2b-q8-ocr --slm qwen3.5-35b-a3b-q4kxl  # per-role override
```

Benchmark:

```
uv run python -m cli.recipe_bench list
uv run python -m cli.recipe_bench check-models --pipelines asr-ocr-qwen27b   # PC reachable, models served
uv run python -m cli.recipe_bench run --pipelines asr-ocr-qwen27b,asr-ocr-gemma26b
```

Direct API calls (any OpenAI-compatible client works):

```
curl -s http://192.168.31.49:8080/v1/models
curl -s http://192.168.31.49:8080/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen35-9b","messages":[{"role":"user","content":"hi"}],"max_tokens":8}'
curl -s http://192.168.31.49:8080/v1/audio/transcriptions -F model=whisper-turbo -F file=@audio.wav -F response_format=json
curl -s http://192.168.31.49:8080/running
curl -s -X POST http://192.168.31.49:8080/api/models/unload
```

PC service management (over `ssh pc`):

```
systemctl status llama-swap
journalctl -u llama-swap -f
sudo systemctl restart llama-swap     # after editing ~/Work/llama/config.yaml
```

## 5. Verified results (2026-11-26)

| Check | Result |
|---|---|
| Caption path, `Ddot2x-IGIO`, `asr-ocr-qwen27b` | complete Hot Chocolate, 8 ingredients; caption 40.4 s, load 3.6 s |
| Remote OCR, `qwen3vl-4b` (Qwen3-VL, since replaced), `Dfkc1b-ofqG` | 28 deduped lines in 39.5 s (load 8.4 s); Ukrainian kept. Adds fillers like "There is no text visible in this video frame." |
| whisper-server direct (before llama-swap entry) | `DcqUwgqugH2` English 0.7 s, `Ddot2x-IGIO` Ukrainian 1.8 s (p=0.99), correct text |
| Full av path through llama-swap, `DcqUwgqugH2 --force-av`, `asr-ocr-qwen27b` with `qwen3vl-4b` OCR | ASR 0.7 s, OCR 15.9 s (12 lines), combine 25.2 s; loads 2.6 / 1.5 / 2.8 s. "Legume Tofu", 1 ingredient, 5 steps (thin; content issue, same as before) |
| Same run with `qwen35-2b` OCR (Qwen3.5-2B Q8_0) | ASR 0.7 s, OCR 8.3 s (14 lines, vs 15.9 s with `qwen3vl-4b`), combine 25.1 s; same recipe. No "There is no text visible…" sentence, but still a `no text` filler |

Outputs: `temp/recipes/remote-only-caption.json`, `temp/recipes/remote-only-av.json`.

## 6. Troubleshooting

| Symptom | Check |
|---|---|
| `llama-swap unreachable at …` | PC awake and on the LAN? IP changed (no DHCP reservation)? `ssh pc systemctl is-active llama-swap` |
| `does not serve 'X'` | ID missing from `config.yaml`, or the service was not restarted after an edit |
| First request of a stage slow | Model load/swap; counted in `load_seconds`. Large models take tens of seconds |
| Request times out (900 s) | `journalctl -u llama-swap -f` for the upstream server log (OOM, bad flags) |
| ASR returns 404/500 | `whisper-turbo` entry needs `--inference-path /v1/audio/transcriptions`; check the binary path and model snapshot path |
| Port reachable from PC but not Mac | `sudo ufw status` must show `8080/tcp ALLOW 192.168.31.0/24` |

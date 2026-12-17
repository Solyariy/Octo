# Handoff: reaching the GPU PC's llama-swap from another project

*Written 2026-12-11 from Octo's repo docs and the `ssh-pc` / `pi-pc` skills. The config in §3.3 was copied verbatim from the live `~/Work/llama/config.yaml` on 2026-12-11, and the reasoning controls in §5 were tested live against every served LLM that day.*

## 1. What you get

- One OpenAI-compatible HTTP endpoint on the LAN: `http://192.168.31.49:8080`, with no auth and no TLS.
- llama-swap loads the model named in each request (only one at a time), proxies to `llama-server` (chat, vision, audio-in) or `whisper-server` (ASR), and unloads after `ttl: 600` s of idle time.
- The client side needs only the Python stdlib plus `numpy` and `Pillow` (for WAV and JPEG encoding). No SDK, no tunnel, no code on the PC.

```
client (Mac / any LAN host) ──HTTP :8080──▶ llama-swap (systemd, 0.0.0.0:8080)
                                               ├─ llama-server   127.0.0.1:${PORT}  (chat / VLM / omni)
                                               └─ whisper-server 127.0.0.1:${PORT}  (/v1/audio/transcriptions)
                                             RTX 4060 Ti 16 GB · 30 GB RAM · Ubuntu
```

## 2. Access prerequisites (client side)

1. Be on the same LAN (`192.168.31.0/24`). ufw on the PC allows 8080 from that subnet only. **Never port-forward 8080**: the API has no auth.
2. Use the IPv4 address. The PC's mDNS name resolves on the Mac only to an IPv6 link-local address. The IP comes from DHCP and a router reservation is still pending, so if the endpoint stops answering, check the IP first.
3. Optional SSH for admin work, in `~/.ssh/config`:
   ```
   Host pc
     HostName 192.168.31.49
     User oleksandr-skoromnov
     IdentityFile ~/.ssh/id_ed25519
   ```
4. Health check:
   ```bash
   U=http://192.168.31.49:8080
   nc -z -G 5 192.168.31.49 8080 && curl -s $U/health; echo
   curl -s $U/v1/models      # served IDs
   curl -s $U/running        # what is loaded right now
   ```

## 3. PC side (already set up; this is how to reproduce it)

### 3.1 Layout

| Thing | Where |
|---|---|
| llama-swap v271, `hf` 2.4.0 | Homebrew, `/home/linuxbrew/.linuxbrew/bin` (non-interactive SSH needs `export PATH=/home/linuxbrew/.linuxbrew/bin:$HOME/.local/bin:$PATH`) |
| llama-swap config | `~/Work/llama/*.yaml` (every `*.yaml` there is merged; `config.yaml` is the main file; back up as `config.yaml.bak` so the backup is not merged) |
| `llama-server` | `~/Work/llama.cpp/build/bin/llama-server`, CUDA build, commit `aace1f594` (2026-12-07) |
| `whisper-server` | `~/Work/whisper.cpp/build/bin/whisper-server`, CUDA build of `ggml-org/whisper.cpp` |
| Weights | `~/.cache/huggingface/hub` (shared by `hf download` and `llama-server -hf`) |

Build either server (CUDA 12.4, arch 89):

```bash
cd ~/Work/<llama.cpp|whisper.cpp>
cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89 -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 10 --target <llama-server|whisper-server>
```

### 3.2 systemd unit (`/etc/systemd/system/llama-swap.service`, source `~/Work/llama/llama-swap.service`)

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

`HOME` is required because `-hf` entries resolve the HF cache from it.

`~/Work/llama/install-service.sh` (run with `ssh -t pc 'sudo ~/Work/llama/install-service.sh'`) does the following:

```bash
cp ~/Work/llama/llama-swap.service /etc/systemd/system/
pkill -x llama-swap || true                      # any hand-started copy
systemctl daemon-reload
systemctl enable --now llama-swap                # starts at boot, restarts on crash
ufw allow from 192.168.31.0/24 to any port 8080 proto tcp
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
```

Undo: `sudo systemctl disable --now llama-swap`, `sudo ufw delete allow from 192.168.31.0/24 to any port 8080 proto tcp`, `sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target`.

`sudo` needs a password, so run it from a real terminal (`ssh -t pc 'sudo …'`). The service does not watch the config, so restart it after every edit: `ssh -t pc 'sudo systemctl restart llama-swap'`.

### 3.3 `~/Work/llama/config.yaml` (verbatim, 2026-12-11)

```yaml
# llama-swap configuration
# Runs as the systemd service llama-swap (~/Work/llama/llama-swap.service) on 0.0.0.0:8080, LAN-only via ufw
# Restart after edits: sudo systemctl restart llama-swap; logs: journalctl -u llama-swap -f
# All *.yml / *.yaml files in this folder are merged.
# Hardware: RTX 4060 Ti 16 GB VRAM, 30 GB RAM

healthCheckTimeout: 300 # seconds to wait for a model to become ready
logLevel: info # debug | info | warn | error
startPort: 10001 # first port handed out to ${PORT}

macros:
  "hub": /home/oleksandr-skoromnov/.cache/huggingface/hub
  "llama-server": >
    /home/oleksandr-skoromnov/Work/llama.cpp/build/bin/llama-server
    --host 127.0.0.1
    --port ${PORT}
    --n-gpu-layers 999
    --flash-attn on
    --jinja
    --ctx-size 16384

models:
  "gemma3-4b":
    name: "Gemma 3 4B IT (Q4_K_M, vision)"
    cmd: |
      ${llama-server}
      -hf ggml-org/gemma-3-4b-it-GGUF:Q4_K_M
    ttl: 600

  "gemma4-12b":
    name: "Gemma 4 12B IT QAT (Q4_0)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--google--gemma-4-12B-it-qat-q4_0-gguf/snapshots/29d097773436b69ff9feafd636ab4cf873786537/gemma-4-12b-it-qat-q4_0.gguf
      --mmproj ${hub}/models--google--gemma-4-12B-it-qat-q4_0-gguf/snapshots/29d097773436b69ff9feafd636ab4cf873786537/mmproj-gemma-4-12b-it-qat-q4_0.gguf
      --ctx-size 32768
    ttl: 600

  "gemma4-26b":
    name: "Gemma 4 26B A4B IT QAT (Q4_0)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--google--gemma-4-26B-A4B-it-qat-q4_0-gguf/snapshots/d1c082be9cf3c8a514acf63b8761f4b41935842e/gemma-4-26B_q4_0-it.gguf
    ttl: 600

  "qwen35-9b":
    name: "Qwen3.5 9B (Q8_0)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--unsloth--Qwen3.5-9B-GGUF/snapshots/3885219b6810b007914f3a7950a8d1b469d598a5/Qwen3.5-9B-Q8_0.gguf
    aliases:
      - "gpt-4o-mini"
    ttl: 600

  "qwen35-27b":
    name: "Qwen3.5 27B (UD-Q3_K_XL)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--unsloth--Qwen3.5-27B-GGUF/snapshots/3221f178a6b842d04f1fb42f1c413534adcc0a6a/Qwen3.5-27B-UD-Q3_K_XL.gguf
    ttl: 600

  "qwen35-35b":
    name: "Qwen3.5 35B A3B (UD-Q4_K_XL, partial CPU)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--unsloth--Qwen3.5-35B-A3B-GGUF/snapshots/bc014a17be43adabd7066b7a86075ff935c6a4e2/Qwen3.5-35B-A3B-UD-Q4_K_XL.gguf
      --n-cpu-moe 16
    ttl: 600

  "qwen3vl-4b":
    name: "Qwen3-VL 4B Instruct (Q8_0, vision F16)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--Qwen--Qwen3-VL-4B-Instruct-GGUF/snapshots/1cd86afb9a95c410a6038ab3b40d8b578c892266/Qwen3VL-4B-Instruct-Q8_0.gguf
      --mmproj ${hub}/models--Qwen--Qwen3-VL-4B-Instruct-GGUF/snapshots/1cd86afb9a95c410a6038ab3b40d8b578c892266/mmproj-Qwen3VL-4B-Instruct-F16.gguf
    ttl: 600

  "qwen3vl-8b":
    name: "Qwen3-VL 8B Instruct (Q8_0, vision F16)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--Qwen--Qwen3-VL-8B-Instruct-GGUF/snapshots/f982a07559d4a2f6c8744d840bf6fccab30eea96/Qwen3VL-8B-Instruct-Q8_0.gguf
      --mmproj ${hub}/models--Qwen--Qwen3-VL-8B-Instruct-GGUF/snapshots/f982a07559d4a2f6c8744d840bf6fccab30eea96/mmproj-Qwen3VL-8B-Instruct-F16.gguf
    ttl: 600

  "whisper-turbo":
    name: "Whisper large-v3-turbo (whisper.cpp, ASR)"
    # whisper.cpp built in ~/Work/whisper.cpp (CUDA); OpenAI-style multipart POST /v1/audio/transcriptions
    cmd: |
      /home/oleksandr-skoromnov/Work/whisper.cpp/build/bin/whisper-server
      --host 127.0.0.1
      --port ${PORT}
      -m ${hub}/models--ggerganov--whisper.cpp/snapshots/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-large-v3-turbo.bin
      --inference-path /v1/audio/transcriptions
      -l auto
    ttl: 600

  "qwen35-2b":
    name: "Qwen3.5 2B (Q8_0, vision F16) - OCR"
    cmd: |
      ${llama-server}
      --model ${hub}/models--unsloth--Qwen3.5-2B-GGUF/snapshots/f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q8_0.gguf
      --mmproj ${hub}/models--unsloth--Qwen3.5-2B-GGUF/snapshots/f6d5376be1edb4d416d56da11e5397a961aca8ae/mmproj-F16.gguf
    ttl: 600

  # Qwen4-35B-A3B: all weights resident in VRAM+RAM (no mmap/lazy -> no SSD reads at decode).
  # Benchmarked 2026-12-07 (q8_0 KV, 200K ctx): ~42 t/s decode at 2K ctx, 33 t/s at 144K, 14.6 GB VRAM, ~27 GB RAM.
  "qwen4-35b":
    name: "Qwen4-35B-A3B (UD-Q4_K_XL, MTP)"
    cmd: |
      ${llama-server}
      --model ${hub}/models--unsloth--Qwen4-35B-A3B-GGUF/snapshots/85a51187d937d87d799be9a10fa30732ee31432c/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf
      --load-mode none --lazy-mode off -ot per_layer_token_embd=CPU
      --n-cpu-moe 28 --ctx-size 204800 -ctk q8_0 -ctv q8_0 -np 1 -b 2048 -ub 512 -t 6 --cache-ram 0
      --spec-type draft-mtp --spec-draft-n-max 2
      --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
    ttl: 600
```

| ID | Size | Inputs | Notes |
|---|---|---|---|
| `whisper-turbo` | | audio | ASR only, `/v1/audio/transcriptions` |
| `qwen35-2b` | 3.4 GB | text, image | Octo's OCR model |
| `qwen3vl-4b` / `qwen3vl-8b` | 8.1 / 12.1 GB | text, image | Instruct builds, not used by Octo |
| `gemma3-4b` | 4.7 GB | text, image | the only `-hf` entry (why the unit sets `HOME`) |
| `qwen35-9b` | 9.3 GB | text | alias `gpt-4o-mini` |
| `qwen35-27b` | 15.3 GB | text | best recipe quality |
| `qwen35-35b` | 14.6 GB | text | MoE, 16 layers of experts in RAM |
| `gemma4-12b` | 8.9 GB | text, image, audio | ctx 32768 |
| `gemma4-26b` | 15.6 GB | text | fastest SLM |
| `qwen4-35b` | 14.6 GB VRAM + ~27 GB RAM | text | Pi's coding model, ctx 204800, MTP; loads in about 60 s |

Model sizing on this GPU: up to about 13.5 GB of weights fits fully in VRAM with a 16k context. Bigger models must be MoE and use `--n-cpu-moe N` (each layer moved to the CPU trades about 0.5 GB of VRAM for 0.5 GB of RAM).

### 3.4 Inspecting and adding models

```bash
P='export PATH=/home/linuxbrew/.linuxbrew/bin:$HOME/.local/bin:$PATH'
ssh pc 'cat ~/Work/llama/config.yaml'                                  # the source of truth
ssh pc 'ls -R ~/.cache/huggingface/hub/models--<org>--<repo>/snapshots/' # <rev> and file names
ssh pc "$P"'; hf cache ls'                                              # what is downloaded
ssh pc "$P"'; llama-swap -config-dir ~/Work/llama -validate'            # before restarting
```

Download a missing model (one quant, not the whole repo; add `--include "*mmproj*"` for vision):

```bash
ssh pc "$P"'; hf download <org>/<repo> --include "*Q4_K_M*.gguf" --dry-run'
ssh pc "$P"'; mkdir -p ~/.local/state/hf; setsid nohup hf download <org>/<repo> --include "*Q4_K_M*.gguf" > ~/.local/state/hf/download.log 2>&1 < /dev/null & disown' </dev/null
hf download ggerganov/whisper.cpp ggml-large-v3-turbo.bin              # Whisper weights (on the PC)
```

## 4. API surface

| Call | Purpose |
|---|---|
| `GET /health` | llama-swap is up |
| `GET /v1/models` | served IDs (`data[].id`) |
| `GET /running` | loaded model(s) and their live flags |
| `POST /v1/chat/completions` | chat, vision (`image_url` parts), audio-in (`input_audio` parts, omni models only). The first call to a model blocks until it is loaded and swaps out whatever was loaded |
| `POST /v1/messages` | Anthropic-style chat (same models; see §5 for its thinking fields) |
| `POST /v1/audio/transcriptions` | multipart, whisper-server (`model`, `file`, `language`, `response_format`) |
| `GET /upstream/<id>/props` | the model's `llama-server` props, including `chat_template` and `chat_template_caps` (loads the model) |
| `POST /api/models/unload` | unload everything, free VRAM |
| `POST /api/models/unload/<id>` | unload one model (`/models/unload` without `/api` is a 404 on v271) |

```bash
curl -s $U/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen35-9b","messages":[{"role":"user","content":"Say ok"}],"max_tokens":8,
       "temperature":0,"reasoning_effort":"none"}'
curl -s $U/v1/audio/transcriptions -F model=whisper-turbo -F file=@audio.wav -F response_format=verbose_json -F language=auto
curl -s -X POST $U/api/models/unload
```

Any OpenAI SDK works too: `base_url=f"{U}/v1"`, any dummy `api_key`.

## 5. Reasoning (thinking) control

**Every thinking-capable model thinks by default.** `llama-server` runs with `--reasoning auto`, so the server enables thinking whenever the template supports it. That holds even for Gemma 4, whose template defaults to off. Thinking tokens count against `max_tokens`: with thinking on, `qwen35-2b` spent about 1,200 tokens (15 s) on a one-line arithmetic question. Send an explicit setting on every request.

### 5.1 What each model accepts

| Model IDs | Template control | Levels that change output | Default |
|---|---|---|---|
| `qwen4-35b` | `reasoning_effort` (graded) + `enable_thinking` | `off`, `low`, `high`, `xhigh` | `high` |
| `qwen35-2b`, `qwen35-9b`, `qwen35-27b`, `qwen35-35b` | `enable_thinking` only | on / off | on |
| `gemma4-12b`, `gemma4-26b` | `enable_thinking` only | on / off | on |
| `qwen3vl-4b`, `qwen3vl-8b` (Instruct), `gemma3-4b` | none (no thinking mode) | — | never thinks |
| `whisper-turbo` | not a chat model | — | — |

`qwen4-35b` measured on a 500-number digit-sum count (answer 68, `temperature: 0`):

| `reasoning_effort` | Completion tokens | Time | Answer |
|---|---|---|---|
| `low` | 512 | 9.6 s | 34 (wrong) |
| `high` (default) | 741 | 14.4 s | 68 |
| `xhigh` | 1,167 | 23.1 s | 68 |
| `high` + `thinking_budget_tokens: 128` | 134 | 3.4 s | 65 (wrong) |

### 5.2 Request fields (`/v1/chat/completions`)

| Field | Effect |
|---|---|
| `"reasoning_effort": "none"` (or `"off"`) | Turns thinking off on **every** model; the models without thinking ignore it. The portable off switch |
| `"reasoning_effort": "low" \| "high" \| "xhigh"` | `qwen4-35b`: sets the level. Qwen3.5 / Gemma 4: silently ignored, so thinking stays on at full length. No-thinking models: ignored |
| `"reasoning_effort": "minimal" \| "medium" \| "max"` | `qwen4-35b`: **HTTP 400** (`supported levels: low, high, xhigh`). Other models: ignored |
| `"chat_template_kwargs": {"enable_thinking": false\|true}` | On/off for Qwen3.5, Gemma 4, Qwen4. It must be a JSON boolean; a string gives HTTP 400 |
| `enable_thinking: false` **plus** `reasoning_effort` other than `none`/`off` | `qwen4-35b`: **HTTP 500** (`Conflicting thinking settings`). Use one field or the other |
| `"thinking_budget_tokens": N` (alias `reasoning_budget_tokens`) | Hard cap on thinking tokens; the server forces the end-of-thinking tag at N. It works on any thinking model, but tight caps cost accuracy (`qwen35-2b` at 32: wrong answer). `-1` = unlimited |
| `"reasoning_budget_message": "..."` | Text injected before the forced end-of-thinking tag |
| `"reasoning_format": "none"` | Keeps the raw `<think>…</think>` in `message.content` instead of splitting it out |

By default the thoughts are returned separately in `choices[0].message.reasoning_content` and `content` holds only the answer, for both the Qwen `<think>` format and the Gemma 4 channel format.

`/v1/messages` (Anthropic style) maps `"output_config": {"effort": "<level>"}` to `reasoning_effort`, and `"thinking": {"type": "enabled", "budget_tokens": N}` to `thinking_budget_tokens`. Thoughts come back as a `thinking` content block. This was verified on `qwen4-35b`.

### 5.3 Per-model defaults on the PC (optional)

To change a model's default rather than send fields on every request, add flags to its `cmd` in `config.yaml`. Request fields still override them. Then restart the service:

- `--reasoning off|on|auto`: thinking default
- `--reasoning-effort low|high|xhigh`: effort default (graded templates only)
- `--reasoning-budget N` and `--reasoning-budget-message "..."`: default thinking cap
- `--chat-template-kwargs '{"enable_thinking":false}'`: any template default

None of these are set today.

To check a model's levels yourself, read `chat_template_caps.reasoning_effort_levels` and `reasoning_effort_rejected` from `GET /upstream/<id>/props`. The levels list is empty for on/off-only templates.

## 6. Client code (drop-in, stdlib + numpy + Pillow)

This is Octo's `src/recipe_parser/models/llama_swap.py` with two changes. The URL comes from the `LLAMA_SWAP_URL` env var instead of Octo's settings module. `chat` takes a `reasoning_effort` argument (default `"none"`, thinking off on every model) instead of hard-coding `enable_thinking: false`.

```python
"""HTTP client for llama-swap on the GPU PC (`LLAMA_SWAP_URL`), stdlib only.

llama-swap loads or swaps whichever model a request names, one at a time, and proxies to
`llama-server` (chat, vision) or `whisper-server` (`/v1/audio/transcriptions`). Chat requests
are greedy; thinking is off unless `reasoning_effort` says otherwise.
"""

import base64
import io
import json
import os
import urllib.error
import urllib.request
import uuid
import wave

import numpy as np
from PIL import Image

LLAMA_SWAP_URL = os.environ.get("LLAMA_SWAP_URL", "http://192.168.31.49:8080")
REQUEST_TIMEOUT_S = 900
PROBE_TIMEOUT_S = 10
NETWORK_ERRORS = (urllib.error.URLError, ConnectionError, TimeoutError)


def base_url() -> str:
    return LLAMA_SWAP_URL.rstrip("/")


def _request(
    path: str,
    data: bytes | None = None,
    content_type: str = "application/json",
    timeout: float = REQUEST_TIMEOUT_S,
) -> dict:
    request = urllib.request.Request(
        f"{base_url()}{path}",
        data=data,
        headers={"Content-Type": content_type} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
    return json.loads(body) if body.strip().startswith(b"{") else {}


def served_models() -> set[str]:
    try:
        payload = _request("/v1/models", timeout=PROBE_TIMEOUT_S)
    except NETWORK_ERRORS as exc:
        raise RuntimeError(f"llama-swap unreachable at {base_url()}: {exc}") from exc
    return {entry["id"] for entry in payload.get("data", [])}


def chat(
    model: str,
    messages: list[dict],
    max_tokens: int,
    timeout: float = REQUEST_TIMEOUT_S,
    reasoning_effort: str = "none",
) -> str:
    """Greedy chat; returns the answer only (thoughts arrive in `reasoning_content`).

    `reasoning_effort`: "none" turns thinking off on every model; "low" / "high" / "xhigh" grade
    it on qwen4-35b; any other value leaves Qwen3.5 / Gemma 4 thinking at full length (see §5).
    `max_tokens` must cover the thinking tokens too.
    """
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0,
        "reasoning_effort": reasoning_effort,
    }
    payload = _request(
        "/v1/chat/completions",
        json.dumps(body).encode(),
        timeout=timeout,
    )
    return (payload["choices"][0]["message"].get("content") or "").strip()


def image_part(image: Image.Image) -> dict:
    """An OpenAI `image_url` content part holding `image` as a base64 JPEG."""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=90)
    encoded = base64.b64encode(buffer.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}


def audio_part(wav: bytes) -> dict:
    """An OpenAI `input_audio` content part holding a WAV clip (llama-server + audio mmproj)."""
    return {
        "type": "input_audio",
        "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"},
    }


def wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    """Mono float32 in [-1, 1] -> 16-bit PCM WAV."""
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(pcm.tobytes())
    return buffer.getvalue()


def transcribe(
    model: str,
    wav: bytes,
    language: str,
    timeout: float = REQUEST_TIMEOUT_S,
) -> dict:
    """`whisper-server` verbose JSON (`text`, detected `language`); `language` may be `auto`."""
    boundary = uuid.uuid4().hex
    fields = {
        "model": model,
        "language": language,
        "response_format": "verbose_json",
        "temperature": "0",
    }
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n".encode()
        + wav
        + f"\r\n--{boundary}--\r\n".encode()
    )
    return _request(
        "/v1/audio/transcriptions",
        b"".join(parts),
        content_type=f"multipart/form-data; boundary={boundary}",
        timeout=timeout,
    )


def unload_all() -> None:
    _request("/api/models/unload", b"", timeout=PROBE_TIMEOUT_S)
```

Usage:

```python
import llama_swap as ls

assert "qwen35-9b" in ls.served_models()
print(ls.chat("qwen35-9b", [{"role": "user", "content": "Say ok"}], max_tokens=8))

# graded reasoning (qwen4-35b only); leave room for the thinking tokens
print(ls.chat("qwen4-35b", [{"role": "user", "content": "..."}], max_tokens=8000,
              reasoning_effort="high"))

# vision (qwen35-2b, qwen3vl-*, gemma3-4b, gemma4-12b)
from PIL import Image
msg = [{"role": "user", "content": [ls.image_part(Image.open("frame.jpg")),
                                    {"type": "text", "text": "Transcribe all visible text."}]}]
print(ls.chat("qwen35-2b", msg, max_tokens=512))

# ASR (16 kHz mono float32 numpy array)
print(ls.transcribe("whisper-turbo", ls.wav_bytes(audio, 16000), language="auto")["text"])

# audio-in chat (gemma4-12b only: its entry has an audio-capable --mmproj)
msg = [{"role": "user", "content": [ls.audio_part(ls.wav_bytes(clip, 16000)),
                                    {"type": "text", "text": "Summarise this clip."}]}]
ls.unload_all()
```

Patterns Octo uses on top of this, which are worth copying:

- **Warm-up before timing**: send a tiny request (`max_tokens=1`) first, so the swap and load time is measured apart from inference. The first call to a cold model can take tens of seconds.
- **Check before running**: compare the needed IDs with `served_models()` and fail with a clear message.
- **One model at a time**: llama-swap serves one model at a time, so two clients that use different models make it swap back and forth. Check `/running` before you unload: the user may be using a loaded model, for example `qwen4-35b` from Pi.

## 7. Troubleshooting

| Symptom | Check |
|---|---|
| `llama-swap unreachable` / connection refused / host down | PC powered on? IP changed (no DHCP reservation)? `nc -z -G 5 192.168.31.49 22`, then `ssh pc systemctl is-active llama-swap` |
| ID missing from `/v1/models` | not in `config.yaml`, or the service was not restarted after an edit |
| First request slow | model load or swap; large models take tens of seconds |
| Timeout (900 s) or 5xx | `ssh pc 'journalctl -u llama-swap -n 80 --no-pager'` shows the upstream log (OOM, bad flags, wrong snapshot path) |
| ASR 404/500 | the whisper entry needs `--inference-path /v1/audio/transcriptions`; check the binary and `.bin` paths |
| Reachable from the PC but not the client | `sudo ufw status` must show `8080/tcp ALLOW 192.168.31.0/24` |
| Slow answers, empty or cut-off `content`, `finish_reason: length` | thinking is on by default and used up `max_tokens`; send `reasoning_effort: "none"` or raise `max_tokens` (§5) |
| `<think>` text in `content` | the request set `reasoning_format: "none"`; drop it to get `reasoning_content` split out |
| 400 `reasoning_effort "…" is not supported` | `qwen4-35b` takes only `low`, `high`, `xhigh`, `off`/`none` |
| 500 `Conflicting thinking settings` | `qwen4-35b` got `enable_thinking: false` together with an effort level; send only one |

Over SSH, never use `pkill -f` or `pgrep -f`: the pattern matches the remote shell's own command line and kills the session. Use `pkill -x <name>`. Background commands need `setsid nohup … < /dev/null & disown`.

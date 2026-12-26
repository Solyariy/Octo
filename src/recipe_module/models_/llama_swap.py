"""HTTP client for llama-swap on the GPU PC (`LLAMA_SWAP_URL`), stdlib only.

llama-swap loads or swaps whichever model a request names, one at a time, and proxies to
`llama-server` (chat, vision) or `whisper-server` (`/v1/audio/transcriptions`). Chat requests
are greedy with `enable_thinking=False`.
"""

import base64
import io
import json
import urllib.error
import urllib.request
import uuid
import wave

import numpy as np
from PIL import Image

from src.settings import main_settings

REQUEST_TIMEOUT_S = 900
PROBE_TIMEOUT_S = 10
NETWORK_ERRORS = (urllib.error.URLError, ConnectionError, TimeoutError)


def base_url() -> str:
    return main_settings.LLAMA_SWAP_URL.rstrip("/")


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
) -> str:
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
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
    image.convert("RGB").save(
        buffer,
        format="JPEG",
        quality=90,
    )
    encoded = base64.b64encode(buffer.getvalue()).decode()
    return {
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
    }


def audio_part(wav: bytes) -> dict:
    """An OpenAI `input_audio` content part holding a WAV clip (llama-server + audio mmproj)."""
    return {
        "type": "input_audio",
        "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"},
    }


def wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    """Mono float32 in [-1, 1] -> 16-bit PCM WAV."""
    pcm = (
        np.clip(
            audio,
            -1.0,
            1.0,
        )
        * 32767
    ).astype("<i2")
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
    _request(
        "/api/models/unload",
        b"",
        timeout=PROBE_TIMEOUT_S,
    )

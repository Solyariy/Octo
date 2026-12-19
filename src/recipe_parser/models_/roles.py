"""Role wrappers over llama-swap models: `Transcriber` (ASR), `FrameReader` (OCR), `TextGenerator`.

Nothing loads locally. `load()` sends a tiny warm-up request so llama-swap has the model in VRAM
before a stage starts: the swap time lands in `load_seconds`, not in stage time. Call it at the
start of every stage, because another stage's request may have swapped the model out.
"""

from abc import ABC, abstractmethod
from time import perf_counter
from typing import Self

import numpy as np
from PIL import Image

from src.recipe_parser.models_ import llama_swap
from src.recipe_parser.models_.registry import ParserModelsEnum, ParserRole
from src.recipe_parser.recipe.prompts import ASR_LANGUAGES, OCR_PROMPT, Message
from src.utils.audio import SPEECH_SAMPLE_RATE
from src.utils.logs import LoggerMixin

OCR_MAX_NEW_TOKENS = 256
# Whisper may detect a neighbouring language; map it back onto the two we accept.
_CYRILLIC_LANGUAGES = {"ru", "be", "bg", "mk", "sr", "kk"}
# whisper-server reports `language` as a full name
_LANGUAGE_CODES = {
    "english": "en",
    "ukrainian": "uk",
    "russian": "ru",
    "belarusian": "be",
    "bulgarian": "bg",
    "macedonian": "mk",
    "serbian": "sr",
    "kazakh": "kk",
}


def restrict_language(detected: str | None) -> str:
    """Speech is English or Ukrainian only: Cyrillic look-alikes become `uk`, the rest `en`."""
    if detected in ASR_LANGUAGES:
        return detected
    return "uk" if detected in _CYRILLIC_LANGUAGES else "en"


class ParserModel(LoggerMixin, ABC):
    """One llama-swap model in one role. Use as a context manager so `unload()` always runs."""

    role: ParserRole

    def __init__(self, model: ParserModelsEnum):
        spec = model.get_spec()
        if spec.role is not self.role:
            raise ValueError(
                f"{model.value} is a {spec.role} model, expected {self.role}",
            )
        self.info = model
        self.spec = spec
        self.swap_id = spec.swap_id
        self.load_seconds = 0.0
        self._checked = False
        self._loaded = False

    def check(self) -> None:
        """Fail early with a clear error if the PC is unreachable or does not serve `swap_id`."""
        if self._checked:
            return
        served = llama_swap.served_models()
        if self.swap_id not in served:
            raise RuntimeError(
                f"{self.info.value}: llama-swap at {llama_swap.base_url()} does not serve "
                f"{self.swap_id!r} (has {sorted(served)})",
            )
        self._checked = True

    def load(self) -> None:
        """Make llama-swap load (or keep) this model; the time adds to `load_seconds`."""
        self.check()
        started = perf_counter()
        self._warm_up()
        seconds = perf_counter() - started
        self.load_seconds += seconds
        self._loaded = True
        self.log_info(
            "Model ready on llama-swap",
            model=self.info.value,
            seconds=round(seconds, 2),
        )

    def unload(self) -> None:
        """Best effort: free the PC's VRAM (llama-swap's `ttl` unloads it anyway)."""
        if not self._loaded:
            return
        self._loaded = False
        try:
            llama_swap.unload_all()
        except llama_swap.NETWORK_ERRORS as exc:
            self.log_info(
                "llama-swap unload failed",
                model=self.info.value,
                error=str(exc),
            )

    @abstractmethod
    def _warm_up(self) -> None: ...

    def __enter__(self) -> Self:
        self.load()
        return self

    def __exit__(self, *exc) -> None:
        self.unload()


class _ChatModel(ParserModel):
    def _warm_up(self) -> None:
        llama_swap.chat(
            self.swap_id,
            [{"role": "user", "content": "ok"}],
            1,
        )


class TextGenerator(_ChatModel):
    role = ParserRole.SLM

    def generate(self, messages: list[Message], max_new_tokens: int) -> str:
        """Greedy chat completion for system/user/assistant `messages`."""
        return llama_swap.chat(
            self.swap_id,
            list(messages),
            max_new_tokens,
        )


class FrameReader(_ChatModel):
    role = ParserRole.OCR

    def read_frame(self, image: Image.Image) -> str:
        """Return the visible text of one frame (may be empty)."""
        content = [llama_swap.image_part(image), {"type": "text", "text": OCR_PROMPT}]
        return llama_swap.chat(
            self.swap_id,
            [{"role": "user", "content": content}],
            OCR_MAX_NEW_TOKENS,
        )

    def read(self, frames: list[Image.Image]) -> list[str]:
        return [self.read_frame(frame) for frame in frames]


class Transcriber(ParserModel):
    role = ParserRole.ASR

    def _warm_up(self) -> None:
        silence = np.zeros(SPEECH_SAMPLE_RATE, dtype=np.float32)
        llama_swap.transcribe(
            self.swap_id,
            llama_swap.wav_bytes(silence, SPEECH_SAMPLE_RATE),
            "en",
        )

    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str:
        """English or Ukrainian, auto-detected; any other detection is re-run as `en`/`uk`."""
        if audio.size == 0:
            return ""
        wav = llama_swap.wav_bytes(audio, sample_rate)
        result = llama_swap.transcribe(
            self.swap_id,
            wav,
            "auto",
        )
        # whisper-server's `language` is a full name; `language_probabilities` uses codes.
        probs: dict[str, float] = result.get("language_probabilities") or {}
        if probs:
            detected = max(probs, key=probs.get)
        else:
            name = result.get("language") or ""
            detected = _LANGUAGE_CODES.get(name, name)
        if detected not in ASR_LANGUAGES:
            language = (
                max(ASR_LANGUAGES, key=lambda code: probs.get(code, 0.0))
                if probs
                else restrict_language(detected)
            )
            result = llama_swap.transcribe(
                self.swap_id,
                wav,
                language,
            )
        return (result.get("text") or "").strip()


ROLE_CLASSES: dict[ParserRole, type[ParserModel]] = {
    ParserRole.ASR: Transcriber,
    ParserRole.OCR: FrameReader,
    ParserRole.SLM: TextGenerator,
}


def build_model(model: ParserModelsEnum) -> ParserModel:
    """The role wrapper for `model` (not loaded yet)."""
    return ROLE_CLASSES[model.get_spec().role](model)

"""Media stages: decode the reel's audio and keyframes on this machine for the llama-swap models.

`transcribe_video` and `read_screen` take an already-built role model and call `load()` first,
so a llama-swap model swap counts as load time. `media_parts` only decodes and encodes.
"""

import re
from pathlib import Path
from time import perf_counter

from src.recipe_parser.models_ import llama_swap
from src.recipe_parser.models_.roles import FrameReader, Transcriber
from src.utils.audio import SPEECH_SAMPLE_RATE, load_audio
from src.utils.video import sample_keyframes

KEYFRAME_FPS = 1.0
MAX_KEYFRAMES = 60
# single-pass: frames share one context with the audio, so fewer than OCR's one-request-per-frame
SINGLE_PASS_MAX_FRAMES = 24
AUDIO_CLIP_SECONDS = 30  # Gemma 4 audio limit per clip
MIN_CLIP_SECONDS = 0.5

_SPACE_RE = re.compile(r"\s+")


def transcribe_video(transcriber: Transcriber, video: Path) -> tuple[str, float]:
    transcriber.load()
    started = perf_counter()
    text = transcriber.transcribe(
        load_audio(video, SPEECH_SAMPLE_RATE),
        SPEECH_SAMPLE_RATE,
    )
    return text, perf_counter() - started


def dedupe_lines(blocks: list[str]) -> list[str]:
    """Split OCR blocks into lines and keep the first occurrence of each (whitespace/case-folded)."""
    seen: set[str] = set()
    lines: list[str] = []
    for block in blocks:
        for line in block.splitlines():
            line = line.strip()
            key = _SPACE_RE.sub(" ", line).casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            lines.append(line)
    return lines


def read_screen(reader: FrameReader, video: Path) -> tuple[list[str], float]:
    reader.load()
    started = perf_counter()
    frames = sample_keyframes(
        video,
        fps=KEYFRAME_FPS,
        max_frames=MAX_KEYFRAMES,
    )
    lines = dedupe_lines(reader.read(frames))
    return lines, perf_counter() - started


def media_parts(video: Path) -> tuple[list[dict], list[dict], float]:
    """Keyframes as `image_url` parts and ≤`AUDIO_CLIP_SECONDS` WAV clips as `input_audio` parts."""
    started = perf_counter()
    frames = sample_keyframes(
        video,
        fps=KEYFRAME_FPS,
        max_frames=SINGLE_PASS_MAX_FRAMES,
    )
    images = [llama_swap.image_part(frame) for frame in frames]
    audio = load_audio(video, SPEECH_SAMPLE_RATE)
    step = AUDIO_CLIP_SECONDS * SPEECH_SAMPLE_RATE
    clips = [
        audio[start : start + step]
        for start in range(
            0,
            audio.size,
            step,
        )
    ]
    audios = [
        llama_swap.audio_part(llama_swap.wav_bytes(clip, SPEECH_SAMPLE_RATE))
        for clip in clips
        if clip.size >= MIN_CLIP_SECONDS * SPEECH_SAMPLE_RATE
    ]
    return images, audios, perf_counter() - started

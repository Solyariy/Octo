"""Stage functions shared by every pipeline in `pipelines/`.

Each takes an already-built role model so pipelines and the benchmark decide which model runs
when. Media stages call `load()` first so a llama-swap model swap counts as load time.
"""

import re
from pathlib import Path
from time import perf_counter

from src.recipe_parser import llama_swap
from src.recipe_parser.heuristics import caption_signal
from src.recipe_parser.json_output import RecipeOutputError, parse_recipe
from src.recipe_parser.prompts import (
    Message,
    caption_messages,
    combine_messages,
    retry_messages,
    single_pass_messages,
)
from src.recipe_parser.roles import FrameReader, TextGenerator, Transcriber
from src.recipe_parser.schemas import Attempt, Evidence, SlmRun
from src.utils.audio import SPEECH_SAMPLE_RATE, load_audio
from src.utils.logs import Logger
from src.utils.video import sample_keyframes

MAX_JSON_ATTEMPTS = 3
SLM_MAX_NEW_TOKENS = 2048
KEYFRAME_FPS = 1.0
MAX_KEYFRAMES = 60
# single-pass: frames share one context with the audio, so fewer than OCR's one-request-per-frame
SINGLE_PASS_MAX_FRAMES = 24
AUDIO_CLIP_SECONDS = 30  # Gemma 4 audio limit per clip
MIN_CLIP_SECONDS = 0.5

_SPACE_RE = re.compile(r"\s+")


def run_slm(generator: TextGenerator, messages: list[Message]) -> SlmRun:
    """Generate and validate, feeding each JSON error back for up to `MAX_JSON_ATTEMPTS`."""
    generator.load()
    run = SlmRun()
    started = perf_counter()
    for _ in range(MAX_JSON_ATTEMPTS):
        attempt_started = perf_counter()
        raw = generator.generate(messages, SLM_MAX_NEW_TOKENS)
        seconds = perf_counter() - attempt_started
        try:
            run.recipe = parse_recipe(raw)
        except RecipeOutputError as exc:
            run.attempts.append(
                Attempt(
                    raw_output=raw,
                    error_kind=exc.kind,
                    error=str(exc),
                    seconds=seconds,
                )
            )
            Logger.warning(
                event="[run_slm]",
                msg="Rejected SLM output",
                model=generator.info.value,
                kind=exc.kind,
                error=str(exc),
            )
            messages = retry_messages(
                messages,
                raw,
                str(exc),
            )
            continue
        run.attempts.append(Attempt(raw_output=raw, seconds=seconds))
        break
    run.seconds = perf_counter() - started
    return run


def parse_caption(generator: TextGenerator, caption: str | None) -> SlmRun | None:
    """None when the heuristic gate says the caption holds no recipe (no SLM call)."""
    if not caption_signal(caption).passed:
        return None
    return run_slm(generator, caption_messages(caption))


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


def combine(generator: TextGenerator, evidence: Evidence) -> SlmRun:
    return run_slm(generator, combine_messages(evidence))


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


def single_pass(
    generator: TextGenerator,
    evidence: Evidence,
    images: list[dict],
    audios: list[dict],
) -> SlmRun:
    return run_slm(
        generator,
        single_pass_messages(
            evidence.caption,
            images,
            audios,
        ),
    )

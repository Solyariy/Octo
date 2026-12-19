"""SLM stages: every recipe-producing model call goes through `run_slm` and its JSON retries.

Each takes an already-built `TextGenerator` so pipelines and the benchmark decide which model
runs when. `run_slm` calls `load()` first so a llama-swap model swap counts as load time.
"""

from time import perf_counter

from src.recipe_parser.models_.roles import TextGenerator
from src.recipe_parser.recipe.heuristics import caption_signal
from src.recipe_parser.recipe.json_output import RecipeOutputError, parse_recipe
from src.recipe_parser.recipe.prompts import (
    Message,
    caption_messages,
    combine_messages,
    retry_messages,
    single_pass_messages,
)
from src.recipe_parser.recipe.schemas import Attempt, Evidence, SlmRun
from src.utils.logs import Logger

MAX_JSON_ATTEMPTS = 3
SLM_MAX_NEW_TOKENS = 2048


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


def combine(generator: TextGenerator, evidence: Evidence) -> SlmRun:
    return run_slm(generator, combine_messages(evidence))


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

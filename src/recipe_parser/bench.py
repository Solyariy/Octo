"""Benchmark runner: compare pipelines from `pipelines.PIPELINES` on prepared reels.

Layout under `RECIPES_TEMP_DIR_PATH`:
- `media/<shortcode>/` — prepared reels (`reels.py`)
- `cache/{asr,ocr}/<model slug>/<shortcode>.json` — media-stage outputs reused across runs
- `runs/<UTC timestamp>/` — written by `reports.write_reports`

Stage-major, so llama-swap swaps each model in once per run. Media stages a pipeline does not
use (no `ocr` role, say) are left out of its evidence and timings. Pipelines whose SLM step is not
caption + combine (a single visual model) need their own SLM step here before they can run.
"""

import json
from dataclasses import dataclass, field

from pydantic import BaseModel

from src.recipe_parser.models import ParserModelsEnum, ParserRole
from src.recipe_parser.pipelines import PIPELINES, PipelineConfig
from src.recipe_parser.reels import Reel
from src.recipe_parser.roles import FrameReader, TextGenerator, Transcriber
from src.recipe_parser.schemas import Evidence, ParsePath, Recipe, SlmRun
from src.recipe_parser.stages import combine, parse_caption, read_screen, transcribe_video
from src.settings import main_settings
from src.utils.logs import Logger

MEDIA_ROLES = (ParserRole.ASR, ParserRole.OCR)


# ---- stage cache -------------------------------------------------------------------------


def _cache_path(
    role: ParserRole,
    model: ParserModelsEnum,
    shortcode: str,
):
    return main_settings.RECIPES_TEMP_DIR_PATH / "cache" / role / model.value / f"{shortcode}.json"


def read_cache(
    role: ParserRole,
    model: ParserModelsEnum,
    shortcode: str,
) -> dict | None:
    path = _cache_path(
        role,
        model,
        shortcode,
    )
    return json.loads(path.read_text()) if path.exists() else None


def _write_cache(
    role: ParserRole,
    model: ParserModelsEnum,
    shortcode: str,
    payload: dict,
) -> None:
    path = _cache_path(
        role,
        model,
        shortcode,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        )
    )


# ---- run ---------------------------------------------------------------------------------


class ReelResult(BaseModel):
    pipeline: str
    shortcode: str
    url: str
    path: ParsePath
    recipe: Recipe | None
    caption_gate: bool
    caption_run: SlmRun | None
    combine_run: SlmRun
    evidence: Evidence
    stage_seconds: dict[str, float]
    pipeline_seconds: float

    @property
    def runs(self) -> list[SlmRun]:
        return [r for r in (self.caption_run, self.combine_run) if r is not None]


@dataclass
class BenchRun:
    results: list[ReelResult] = field(default_factory=list)
    load_seconds: dict[str, float] = field(default_factory=dict)


def _run_media_stage(
    role: ParserRole,
    model: ParserModelsEnum,
    reels: list[Reel],
) -> float:
    """Fill the `role` cache for `reels`; returns the llama-swap load time."""
    built = Transcriber(model) if role is ParserRole.ASR else FrameReader(model)
    with built:
        for reel in reels:
            if role is ParserRole.ASR:
                text, seconds = transcribe_video(built, reel.video)
                payload = {"text": text, "seconds": seconds}
            else:
                lines, seconds = read_screen(built, reel.video)
                payload = {"lines": lines, "seconds": seconds}
            _write_cache(
                role,
                model,
                reel.shortcode,
                payload,
            )
            Logger.info(
                event="[bench]",
                msg=f"{role} done",
                model=model.value,
                reel=reel.shortcode,
            )
        return built.load_seconds


def _evidence(reel: Reel, config: PipelineConfig) -> Evidence:
    evidence = Evidence(caption=reel.caption)
    if ParserRole.ASR in config.models:
        evidence.transcript = read_cache(
            ParserRole.ASR,
            config.models[ParserRole.ASR],
            reel.shortcode,
        )["text"]
    if ParserRole.OCR in config.models:
        evidence.overlay_text = read_cache(
            ParserRole.OCR,
            config.models[ParserRole.OCR],
            reel.shortcode,
        )["lines"]
    return evidence


def run_bench(pipeline_names: list[str], reels: list[Reel]) -> BenchRun:
    configs = {name: PIPELINES[name] for name in pipeline_names}
    no_slm = [name for name, c in configs.items() if ParserRole.SLM not in c.models]
    if no_slm:
        raise ValueError(
            f"The benchmark needs an SLM role; not supported yet: {no_slm}",
        )
    bench = BenchRun()
    for role in MEDIA_ROLES:
        for model in sorted(
            {c.models[role] for c in configs.values() if role in c.models},
        ):
            missing = [
                r
                for r in reels
                if read_cache(
                    role,
                    model,
                    r.shortcode,
                )
                is None
            ]
            if missing:
                bench.load_seconds[model.value] = _run_media_stage(
                    role,
                    model,
                    missing,
                )

    for slm in sorted({c.models[ParserRole.SLM] for c in configs.values()}):
        users = {name: c for name, c in configs.items() if c.models[ParserRole.SLM] is slm}
        with TextGenerator(slm) as generator:
            for reel in reels:
                caption_run = parse_caption(generator, reel.caption)
                for name, config in users.items():
                    evidence = _evidence(reel, config)
                    bench.results.append(
                        _reel_result(
                            name,
                            reel,
                            caption_run,
                            combine(generator, evidence),
                            evidence,
                        )
                    )
            bench.load_seconds[slm.value] = generator.load_seconds
    order = {name: i for i, name in enumerate(pipeline_names)}
    bench.results.sort(key=lambda r: (order[r.pipeline], r.shortcode))
    return bench


def _reel_result(
    name: str,
    reel: Reel,
    caption_run: SlmRun | None,
    combine_run: SlmRun,
    evidence: Evidence,
) -> ReelResult:
    """Apply the production rule: a complete caption recipe wins and skips the media stages."""
    config = PIPELINES[name]
    stage_seconds = {
        role.value: read_cache(
            role,
            config.models[role],
            reel.shortcode,
        )["seconds"]
        for role in MEDIA_ROLES
        if role in config.models
    }
    stage_seconds["combine"] = combine_run.seconds
    if caption_run is not None:
        stage_seconds["caption"] = caption_run.seconds
    caption_ok = caption_run is not None and caption_run.recipe is not None
    caption_ok = caption_ok and caption_run.recipe.is_complete()
    pipeline_seconds = stage_seconds["caption"] if caption_ok else sum(stage_seconds.values())
    return ReelResult(
        pipeline=name,
        shortcode=reel.shortcode,
        url=reel.url,
        path="caption" if caption_ok else "av",
        recipe=caption_run.recipe if caption_ok else combine_run.recipe,
        caption_gate=caption_run is not None,
        caption_run=caption_run,
        combine_run=combine_run,
        evidence=evidence,
        stage_seconds=stage_seconds,
        pipeline_seconds=pipeline_seconds,
    )

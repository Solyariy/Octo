"""`ParsePipeline`: the caption-first contract every parsing approach shares.

A pipeline names the roles it needs (`roles`) and implements `parse_media`, the fallback that
runs when the caption alone gives no complete recipe. `PipelineConfig` binds a pipeline class to
one model per role; the registry lives in `pipelines/__init__.py`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from src.recipe_parser.models_.registry import ParserModelsEnum, ParserRole
from src.recipe_parser.models_.roles import ParserModel, TextGenerator, build_model
from src.recipe_parser.recipe.schemas import Evidence, ParseResult, SlmRun
from src.recipe_parser.stages.slm import parse_caption
from src.utils.logs import LoggerMixin


class ParsePipeline(LoggerMixin, ABC):
    """One reel end to end. Models are built lazily on llama-swap; callers own `unload()`."""

    kind: ClassVar[str]
    roles: ClassVar[tuple[ParserRole, ...]]

    def __init__(self, models: dict[ParserRole, ParserModelsEnum]):
        if set(models) != set(self.roles):
            raise ValueError(
                f"{self.kind} needs models for {[r.value for r in self.roles]}, got "
                f"{[r.value for r in models]}",
            )
        self.models: dict[ParserRole, ParserModel] = {
            role: build_model(model) for role, model in models.items()
        }

    @property
    def model_names(self) -> dict[str, str]:
        return {role.value: model.info.value for role, model in self.models.items()}

    @property
    @abstractmethod
    def caption_generator(self) -> TextGenerator:
        """The text model that tries the caption first."""

    @abstractmethod
    def parse_media(
            self,
            video: Path,
            evidence: Evidence,
            stage_seconds: dict[str, float],
    ) -> SlmRun:
        """Fill `evidence` and `stage_seconds` from the video and return the final SLM run."""

    def parse(
            self,
            video: Path,
            caption: str | None,
            *,
            force_av: bool = False,
    ) -> ParseResult:
        """Caption gate → caption parse; a complete recipe returns unless `force_av`."""
        evidence = Evidence(caption=caption or "")
        stage_seconds: dict[str, float] = {}

        caption_run = parse_caption(self.caption_generator, caption)
        if caption_run is not None:
            stage_seconds["caption"] = caption_run.seconds
        caption_complete = caption_run is not None and caption_run.recipe is not None
        caption_complete = caption_complete and caption_run.recipe.is_complete()
        if caption_complete and not force_av:
            self.log_info("Recipe taken from caption", video=str(video))
            return ParseResult(
                recipe=caption_run.recipe,
                path="caption",
                evidence=evidence,
                caption_run=caption_run,
                stage_seconds=stage_seconds,
                models=self.model_names,
            )

        combine_run = self.parse_media(
            video,
            evidence,
            stage_seconds,
        )
        return ParseResult(
            recipe=caption_run.recipe if caption_complete else combine_run.recipe,
            path="caption" if caption_complete else "av",
            evidence=evidence,
            caption_run=caption_run,
            combine_run=combine_run,
            stage_seconds=stage_seconds,
            models=self.model_names,
        )

    def unload(self) -> None:
        for model in self.models.values():
            model.unload()


@dataclass(frozen=True)
class PipelineConfig:
    pipeline: type[ParsePipeline]
    models: dict[ParserRole, ParserModelsEnum]

    def __post_init__(self) -> None:
        for role, model in self.models.items():
            if model.get_spec().role is not role:
                raise ValueError(
                    f"{model.value} is a {model.get_spec().role} model, not {role}",
                )

    def build(
            self,
            overrides: dict[ParserRole, ParserModelsEnum] | None = None,
    ) -> ParsePipeline:
        return self.pipeline({**self.models, **(overrides or {})})

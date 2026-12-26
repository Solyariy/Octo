"""Named pipeline configs from a YAML file (the repo root's `pipeline-configs.yaml`).

Shape:

    configs:
      <name>:
        keywords: "a,b,c"          # optional aliases, comma-separated string or list
        pipeline: "asr-ocr-slm"    # a `ParsePipeline.kind`
        components:                # role -> `ParserModelsEnum` slug, exactly the kind's roles
          asr: "whisper-large-v3-turbo"
          ocr: "qwen3.5-2b-q8-ocr"
          slm: "qwen3.5-27b-q3kxl"
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.recipe_module.models_.registry import ParserModelsEnum, ParserRole
from src.recipe_module.pipelines.asr_ocr_slm import AsrOcrSlmPipeline
from src.recipe_module.pipelines.base import ParsePipeline, PipelineConfig
from src.recipe_module.pipelines.single_pass import SinglePassPipeline
from src.settings import main_settings

DEFAULT_CONFIGS_PATH = main_settings.ROOT_PATH / "pipeline-configs.yaml"
PIPELINE_KINDS: dict[str, type[ParsePipeline]] = {
    cls.kind: cls for cls in (AsrOcrSlmPipeline, SinglePassPipeline)
}


@dataclass(frozen=True)
class NamedPipelineConfig:
    name: str
    keywords: tuple[str, ...]
    config: PipelineConfig


def _keywords(raw: str | list[str] | None) -> tuple[str, ...]:
    items = raw.split(",") if isinstance(raw, str) else raw or []
    return tuple(item.strip() for item in items if item.strip())


def _parse_entry(name: str, entry: dict) -> NamedPipelineConfig:
    kind = entry.get("pipeline")
    if kind not in PIPELINE_KINDS:
        raise ValueError(
            f"config {name!r}: unknown pipeline {kind!r}, known: {list(PIPELINE_KINDS)}"
        )
    try:
        models = {
            ParserRole(role): ParserModelsEnum(slug)
            for role, slug in (entry.get("components") or {}).items()
        }
    except ValueError as exc:
        raise ValueError(f"config {name!r}: {exc}") from exc
    pipeline = PIPELINE_KINDS[kind]
    if set(models) != set(pipeline.roles):
        raise ValueError(
            f"config {name!r}: {kind} needs components {[r.value for r in pipeline.roles]}, "
            f"got {[r.value for r in models]}",
        )
    return NamedPipelineConfig(
        name=name,
        keywords=_keywords(entry.get("keywords")),
        config=PipelineConfig(pipeline, models),
    )


def load_pipeline_configs(
        path: Path = DEFAULT_CONFIGS_PATH,
) -> list[NamedPipelineConfig]:
    data = yaml.safe_load(path.read_text()) or {}
    configs = [_parse_entry(name, entry) for name, entry in (data.get("configs") or {}).items()]
    seen: dict[str, str] = {}
    for named in configs:
        for alias in (named.name, *named.keywords):
            if seen.setdefault(alias, named.name) != named.name:
                raise ValueError(
                    f"{alias!r} names both {seen[alias]!r} and {named.name!r}",
                )
    return configs


def find_pipeline_config(
        name: str,
        path: Path = DEFAULT_CONFIGS_PATH,
) -> NamedPipelineConfig:
    """Match `name` against config names first, then keywords."""
    configs = load_pipeline_configs(path)
    for named in configs:
        if name == named.name:
            return named
    for named in configs:
        if name in named.keywords:
            return named
    known = {named.name: list(named.keywords) for named in configs}
    raise KeyError(f"no pipeline config named {name!r} in {path}; known: {known}")

"""ASR/OCR stage cache: `RECIPES_TEMP_DIR_PATH/cache/{asr,ocr}/<model slug>/<shortcode>.json`.

Media-stage outputs are reused across benchmark runs; delete a model's folder to re-measure it.
"""

import json
from pathlib import Path

from src.recipe_parser.models_.registry import ParserModelsEnum, ParserRole
from src.settings import main_settings


def _cache_path(
        role: ParserRole,
        model: ParserModelsEnum,
        shortcode: str,
) -> Path:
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


def write_cache(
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

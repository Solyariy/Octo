"""Parsing-pipeline registry. Every model runs on the GPU PC through llama-swap.

Names are `<kind prefix>-<slm>`: `asr-ocr-*` is `AsrOcrSlmPipeline`. `SinglePassPipeline`
(`single-pass`) runs only from `pipeline-configs.yaml` (`make run`): the benchmark cannot run it
yet, so it is not registered here.
"""

from src.recipe_parser.models_.registry import ParserModelsEnum as M
from src.recipe_parser.models_.registry import ParserRole
from src.recipe_parser.pipelines.asr_ocr_slm import AsrOcrSlmPipeline
from src.recipe_parser.pipelines.base import ParsePipeline, PipelineConfig

ASR, OCR, SLM = ParserRole.ASR, ParserRole.OCR, ParserRole.SLM


def _asr_ocr(slm: M) -> PipelineConfig:
    return PipelineConfig(
        AsrOcrSlmPipeline,
        {ASR: M.WHISPER_TURBO, OCR: M.QWEN35_2B_OCR, SLM: slm},
    )


PIPELINES: dict[str, PipelineConfig] = {
    "asr-ocr-qwen9b": _asr_ocr(M.QWEN35_9B),
    "asr-ocr-qwen27b": _asr_ocr(M.QWEN35_27B),
    "asr-ocr-qwen35b": _asr_ocr(M.QWEN35_35B_A3B),
    "asr-ocr-gemma12b": _asr_ocr(M.GEMMA4_12B),
    "asr-ocr-gemma26b": _asr_ocr(M.GEMMA4_26B_A4B),
}
DEFAULT_PIPELINE = "asr-ocr-qwen27b"

__all__ = ["DEFAULT_PIPELINE", "PIPELINES", "ParsePipeline", "PipelineConfig"]

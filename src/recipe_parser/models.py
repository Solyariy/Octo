"""Every parser model is served by llama-swap on the GPU PC; nothing runs on this machine."""

from dataclasses import dataclass
from enum import StrEnum


class ParserRole(StrEnum):
    ASR = "asr"
    OCR = "ocr"
    SLM = "slm"


@dataclass(frozen=True)
class ParserModelSpec:
    """`swap_id` is the llama-swap model ID on the PC; `repo` records where its weights come from.

    Quant, context size, mmproj and `--n-cpu-moe` live in the PC's `~/Work/llama/config.yaml`.
    `omni` marks an SLM that takes images and audio in one chat request (its llama-swap entry
    has `--mmproj`); only those can run the `single-pass` pipeline.
    """

    role: ParserRole
    swap_id: str
    repo: str
    omni: bool = False


class ParserModelsEnum(StrEnum):
    """Values are stable slugs used in cache paths, CLI flags and benchmark output."""

    # ASR: Whisper only (whisper.cpp `whisper-server`); Qwen3-ASR has no Ukrainian.
    WHISPER_TURBO = "whisper-large-v3-turbo"
    # OCR on keyframes: Qwen3.5 is natively multimodal (llama-server + mmproj)
    QWEN35_2B_OCR = "qwen3.5-2b-q8-ocr"
    # SLM: text -> recipe JSON (GGUF quants sized for the 16 GB GPU)
    QWEN35_9B = "qwen3.5-9b-q8"
    QWEN35_27B = "qwen3.5-27b-q3kxl"
    QWEN35_35B_A3B = "qwen3.5-35b-a3b-q4kxl"
    GEMMA4_12B = "gemma-4-12b-qat-q4"
    GEMMA4_26B_A4B = "gemma-4-26b-a4b-qat-q4"

    def get_spec(self) -> ParserModelSpec:
        return PARSER_MODEL_CONFIG[self]


PARSER_MODEL_CONFIG: dict[ParserModelsEnum, ParserModelSpec] = {
    ParserModelsEnum.WHISPER_TURBO: ParserModelSpec(
        ParserRole.ASR,
        "whisper-turbo",
        "ggerganov/whisper.cpp",
    ),
    ParserModelsEnum.QWEN35_2B_OCR: ParserModelSpec(
        ParserRole.OCR,
        "qwen35-2b",
        "unsloth/Qwen3.5-2B-GGUF",
    ),
    ParserModelsEnum.QWEN35_9B: ParserModelSpec(
        ParserRole.SLM,
        "qwen35-9b",
        "unsloth/Qwen3.5-9B-GGUF",
    ),
    ParserModelsEnum.QWEN35_27B: ParserModelSpec(
        ParserRole.SLM,
        "qwen35-27b",
        "unsloth/Qwen3.5-27B-GGUF",
    ),
    ParserModelsEnum.QWEN35_35B_A3B: ParserModelSpec(
        ParserRole.SLM,
        "qwen35-35b",
        "unsloth/Qwen3.5-35B-A3B-GGUF",
    ),
    ParserModelsEnum.GEMMA4_12B: ParserModelSpec(
        ParserRole.SLM,
        "gemma4-12b",
        "google/gemma-4-12B-it-qat-q4_0-gguf",
        omni=True,
    ),
    ParserModelsEnum.GEMMA4_26B_A4B: ParserModelSpec(
        ParserRole.SLM,
        "gemma4-26b",
        "google/gemma-4-26B-A4B-it-qat-q4_0-gguf",
    ),
}

_unregistered = [m.name for m in ParserModelsEnum if m not in PARSER_MODEL_CONFIG]
if _unregistered:
    raise RuntimeError(f"ParserModelsEnum members without a spec: {_unregistered}")


def models_for(role: ParserRole) -> list[ParserModelsEnum]:
    return [m for m in ParserModelsEnum if m.get_spec().role is role]

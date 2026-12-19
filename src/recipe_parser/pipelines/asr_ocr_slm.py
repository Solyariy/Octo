"""ASR + OCR + SLM: Whisper transcript and keyframe OCR, merged with the caption by one SLM run."""

from pathlib import Path

from src.recipe_parser.models_.registry import ParserRole
from src.recipe_parser.models_.roles import FrameReader, TextGenerator, Transcriber
from src.recipe_parser.pipelines.base import ParsePipeline
from src.recipe_parser.recipe.schemas import Evidence, SlmRun
from src.recipe_parser.stages.media import read_screen, transcribe_video
from src.recipe_parser.stages.slm import combine


class AsrOcrSlmPipeline(ParsePipeline):
    kind = "asr-ocr-slm"
    roles = (ParserRole.ASR, ParserRole.OCR, ParserRole.SLM)

    @property
    def caption_generator(self) -> TextGenerator:
        return self.models[ParserRole.SLM]

    def parse_media(
            self,
            video: Path,
            evidence: Evidence,
            stage_seconds: dict[str, float],
    ) -> SlmRun:
        transcriber: Transcriber = self.models[ParserRole.ASR]
        reader: FrameReader = self.models[ParserRole.OCR]
        evidence.transcript, stage_seconds["asr"] = transcribe_video(transcriber, video)
        evidence.overlay_text, stage_seconds["ocr"] = read_screen(reader, video)
        combine_run = combine(self.caption_generator, evidence)
        stage_seconds["combine"] = combine_run.seconds
        return combine_run

"""Single pass: one omni SLM gets the caption, keyframes and audio clips in one request.

No Whisper and no OCR model: the SLM (`ParserModelSpec.omni`, llama-swap entry with `--mmproj`)
hears the speech and reads the frames itself. `Evidence` keeps only the caption.
"""

from pathlib import Path

from src.recipe_parser.models_.registry import ParserModelsEnum, ParserRole
from src.recipe_parser.models_.roles import TextGenerator
from src.recipe_parser.pipelines.base import ParsePipeline
from src.recipe_parser.recipe.schemas import Evidence, SlmRun
from src.recipe_parser.stages.media import media_parts
from src.recipe_parser.stages.slm import single_pass


class SinglePassPipeline(ParsePipeline):
    kind = "single-pass"
    roles = (ParserRole.SLM,)

    def __init__(self, models: dict[ParserRole, ParserModelsEnum]):
        slm = models.get(ParserRole.SLM)
        if slm is not None and not slm.get_spec().omni:
            raise ValueError(
                f"{self.kind} needs an omni SLM (images + audio), {slm.value} is text-only",
            )
        super().__init__(models)

    @property
    def caption_generator(self) -> TextGenerator:
        return self.models[ParserRole.SLM]

    def parse_media(
            self,
            video: Path,
            evidence: Evidence,
            stage_seconds: dict[str, float],
    ) -> SlmRun:
        images, audios, stage_seconds["media"] = media_parts(video)
        self.log_info(
            "Single-pass media",
            video=str(video),
            frames=len(images),
            audio_clips=len(audios),
        )
        run = single_pass(
            self.caption_generator,
            evidence,
            images,
            audios,
        )
        stage_seconds["single_pass"] = run.seconds
        return run

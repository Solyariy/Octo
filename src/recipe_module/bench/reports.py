"""Benchmark reports in `RECIPES_TEMP_DIR_PATH/runs/<UTC>/`: `results.jsonl`, `summary.csv`,
`pipelines.json` and `judge/<shortcode>.md` (evidence + every pipeline's recipe)."""

import csv
import json
import statistics
from pathlib import Path

from src.recipe_module.bench.runner import BenchRun, ReelResult
from src.recipe_module.models_.registry import ParserRole
from src.recipe_module.pipelines import PIPELINES
from src.settings import main_settings
from src.utils.order import get_datetime_utc


def write_reports(bench: BenchRun, pipeline_names: list[str]) -> Path:
    run_dir = (
        main_settings.RECIPES_TEMP_DIR_PATH / "runs" / get_datetime_utc().strftime("%Y%m%dT%H%M%SZ")
    )
    (run_dir / "judge").mkdir(parents=True)
    with (run_dir / "results.jsonl").open("w") as f:
        for result in bench.results:
            f.write(result.model_dump_json() + "\n")
    _write_summary(
        run_dir / "summary.csv",
        bench,
        pipeline_names,
    )
    _write_judge(run_dir / "judge", bench)
    (run_dir / "pipelines.json").write_text(
        json.dumps(
            {
                n: {role.value: m.value for role, m in PIPELINES[n].models.items()}
                for n in pipeline_names
            },
            indent=2,
        )
    )
    return run_dir


def _stats(values: list[float]) -> tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0
    return statistics.fmean(values), statistics.median(values), max(values)


def summarize(bench: BenchRun, pipeline_names: list[str]) -> list[dict]:
    rows = []
    for name in pipeline_names:
        results = [r for r in bench.results if r.pipeline == name]
        attempts = [a for r in results for run in r.runs for a in run.attempts]
        mean, p50, peak = _stats([r.pipeline_seconds for r in results])
        row = {
            "pipeline": name,
            "reels": len(results),
            "caption_path": sum(r.path == "caption" for r in results),
            "av_path": sum(r.path == "av" for r in results),
            "final_failures": sum(r.recipe is None for r in results),
            "slm_attempts": len(attempts),
            "json_errors": sum(a.error_kind is not None for a in attempts),
            "parse_errors": sum(a.error_kind == "parse" for a in attempts),
            "validation_errors": sum(a.error_kind == "validation" for a in attempts),
            "reel_s_mean": round(mean, 2),
            "reel_s_p50": round(p50, 2),
            "reel_s_max": round(peak, 2),
        }
        for stage in ("caption", "asr", "ocr", "combine"):
            values = [r.stage_seconds[stage] for r in results if stage in r.stage_seconds]
            row[f"{stage}_s_mean"] = round(_stats(values)[0], 2)
        loads = [bench.load_seconds.get(m.value) for m in PIPELINES[name].models.values()]
        row["load_s"] = round(sum(s for s in loads if s is not None), 2)
        rows.append(row)
    return rows


def _write_summary(
        path: Path,
        bench: BenchRun,
        pipeline_names: list[str],
) -> None:
    rows = summarize(bench, pipeline_names)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_judge(directory: Path, bench: BenchRun) -> None:
    """One markdown per reel: shared evidence, then every pipeline's final recipe."""
    by_reel: dict[str, list[ReelResult]] = {}
    for result in bench.results:
        by_reel.setdefault(result.shortcode, []).append(result)
    for shortcode, results in by_reel.items():
        first = results[0]
        parts = [
            f"# {shortcode}",
            f"URL: {first.url}",
            "## Description",
            first.evidence.caption.strip() or "(empty)",
        ]
        transcripts = {
            PIPELINES[r.pipeline].models[ParserRole.ASR]: r.evidence.transcript
            for r in results
            if ParserRole.ASR in PIPELINES[r.pipeline].models
        }
        overlays = {
            PIPELINES[r.pipeline].models[ParserRole.OCR]: r.evidence.overlay_text
            for r in results
            if ParserRole.OCR in PIPELINES[r.pipeline].models
        }
        for model, text in transcripts.items():
            parts += [f"## Transcript ({model.value})", text or "(empty)"]
        for model, lines in overlays.items():
            parts += [
                f"## On-screen text ({model.value})",
                "\n".join(lines) or "(empty)",
            ]
        for result in results:
            recipe = result.recipe.model_dump_json(indent=2) if result.recipe else "null"
            errors = sum(run.json_errors for run in result.runs)
            parts += [
                f"## Recipe from `{result.pipeline}` (path={result.path}, json_errors={errors}, "
                f"{result.pipeline_seconds:.1f}s)",
                f"```json\n{recipe}\n```",
            ]
        (directory / f"{shortcode}.md").write_text("\n\n".join(parts) + "\n")

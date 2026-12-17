"""Render parsed recipes as clean Markdown (`make format-recipe`).

Run with:

    uv run python -m cli.recipe_format <folder>

Reads every `temp/recipes/parsed/<folder>/*.json` (`ParseResult` written by `cli.recipe_run`) and
writes `temp/recipes/cleaned/<folder>/<same stem>.md` with only the recipe: title, servings and
time, ingredients, steps and equipment. Existing Markdown files are overwritten. Exits 1 if a file
does not parse or holds no recipe.
"""

import argparse

from pydantic import ValidationError

from src.recipe_parser.recipe.schemas import Ingredient, ParseResult, Recipe, Step
from src.settings import main_settings


def _number(value: float) -> str:
    return f"{value:g}"


def _ingredient(item: Ingredient) -> str:
    quantity = item.quantity
    amount = _number(quantity) if isinstance(quantity, float | int) else quantity
    measure = " ".join(part for part in (amount, item.unit) if part)
    line = f"{measure} {item.name}" if measure else item.name
    return f"- {line}, {item.notes}" if item.notes else f"- {line}"


def _step(step: Step) -> str:
    extras = []
    if step.temperature:
        extras.append(f"{_number(step.temperature.value)} °{step.temperature.unit}")
    if step.duration_min is not None:
        extras.append(f"{_number(step.duration_min)} min")
    suffix = f" _({', '.join(extras)})_" if extras else ""
    return f"{step.order}. {step.instruction}{suffix}"


def recipe_markdown(recipe: Recipe) -> str:
    lines = [f"# {recipe.title or 'Untitled recipe'}", ""]
    facts = []
    if recipe.servings:
        facts.append(f"**Servings:** {recipe.servings}")
    if recipe.total_time_min is not None:
        facts.append(f"**Total time:** {_number(recipe.total_time_min)} min")
    if facts:
        lines += [" · ".join(facts), ""]
    if recipe.ingredients:
        lines += ["## Ingredients", "", *map(_ingredient, recipe.ingredients), ""]
    if recipe.steps:
        steps = sorted(recipe.steps, key=lambda step: step.order)
        lines += ["## Steps", "", *map(_step, steps), ""]
    if recipe.equipment:
        lines += ["## Equipment", "", ", ".join(recipe.equipment), ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("folder", help="Folder name under temp/recipes/parsed/")
    args = parser.parse_args()

    src_dir = main_settings.RECIPES_TEMP_DIR_PATH / "parsed" / args.folder
    if not src_dir.is_dir():
        parser.error(f"no such folder: {src_dir}")
    out_dir = main_settings.RECIPES_TEMP_DIR_PATH / "cleaned" / args.folder
    out_dir.mkdir(parents=True, exist_ok=True)

    failed = 0
    for path in sorted(src_dir.glob("*.json")):
        try:
            recipe = ParseResult.model_validate_json(path.read_text()).recipe
        except ValidationError as exc:
            failed += 1
            print(f"{path.name}: invalid ParseResult ({exc.error_count()} errors)")
            continue
        if recipe is None:
            failed += 1
            print(f"{path.name}: NO RECIPE, skipped")
            continue
        out = out_dir / f"{path.stem}.md"
        out.write_text(recipe_markdown(recipe))
        print(f"{path.name} -> {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

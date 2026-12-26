# seeds DOX

## Purpose

- Versioned post url lists fed to `cli` scripts

## Ownership

- `seed_urls.txt` — the seed post urls; default `--file` of `cli/seeder.py` (`make seed`)
- `seed_urls_recipies.txt` — the recipe test set: cooking reels whose recipe lives in the description, the audio or on-screen text; default `--file` of `cli/recipe_bench.py`

## Local Contracts

- Keep `seed_urls.txt` urls stripped of share/tracking query params so the unique `(user_id, url)` on `posts` dedups them
- `cli` scripts resolve these files relative to the repository root; renaming or moving one means updating that script's default path, its docstring and the `Makefile` help

## Work Guidance

## Verification

## Child DOX Index

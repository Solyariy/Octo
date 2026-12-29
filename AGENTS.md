# DOX framework

- DOX is highly performant AGENTS.md hierarchy installed here
- Agent must follow DOX instructions across any edits

## Core Contract

- AGENTS.md files are binding work contracts for their subtrees
- Work products, source materials, instructions, records, assets, and durable docs must stay understandable from the nearest applicable AGENTS.md plus every parent AGENTS.md above it

## Read Before Editing

1. Read the root AGENTS.md
2. Identify every file or folder you expect to touch
3. Walk from the repository root to each target path
4. Read every AGENTS.md found along each route
5. If a parent AGENTS.md lists a child AGENTS.md whose scope contains the path, read that child and continue from there
6. Use the nearest AGENTS.md as the local contract and parent docs for repo-wide rules
7. If docs conflict, the closer doc controls local work details, but no child doc may weaken DOX

Do not rely on memory. Re-read the applicable DOX chain in the current session before editing.

## Update After Editing

Every meaningful change requires a DOX pass before the task is done.

Update the closest owning AGENTS.md when a change affects:

- purpose, scope, ownership, or responsibilities
- durable structure, contracts, workflows, or operating rules
- required inputs, outputs, permissions, constraints, side effects, or artifacts
- user preferences about behavior, communication, process, organization, or quality
- AGENTS.md creation, deletion, move, rename, or index contents

Update parent docs when parent-level structure, ownership, workflow, or child index changes. Update child docs when parent changes alter local rules. Remove stale or contradictory text immediately. Small edits that do not change behavior or contracts may leave docs unchanged, but the DOX pass still must happen.

## Hierarchy

- Root AGENTS.md is the DOX rail: project-wide instructions, global preferences, durable workflow rules, and the top-level Child DOX Index
- Child AGENTS.md files own domain-specific instructions and their own Child DOX Index
- Each parent explains what its direct children cover and what stays owned by the parent
- The closer a doc is to the work, the more specific and practical it must be

## Child Doc Shape

- Create a child AGENTS.md when a folder becomes a durable boundary with its own purpose, rules, responsibilities, workflow, materials, or quality standards
- Work Guidance must reflect the current standards of the project or user instructions; if there are no specific standards or instructions yet, leave it empty
- Verification must reflect an existing check; if no verification framework exists yet, leave it empty and update it when one exists

Default section order:
- Purpose
- Ownership
- Local Contracts
- Work Guidance
- Verification
- Child DOX Index

## Splitting

- Split a code file when it holds more than one responsibility; past ~300 lines, re-check whether it does. Line count alone is never the reason to split
- Split a child AGENTS.md when it exceeds ~60 lines or when one subfolder's details dominate it: move those details into that subfolder's own AGENTS.md and leave a one-line entry in the parent's Child DOX Index. The parent keeps only rules shared by all its children
- Never split an AGENTS.md into sibling files (`AGENTS_<topic>.md`); every doc must be reachable by walking from the root to the target path
- The root AGENTS.md is exempt from the line limit because it carries the DOX protocol, but project detail that belongs to one subtree still moves down

## Style

- Keep docs concise, current, and operational
- Document stable contracts, not diary entries
- Put broad rules in parent docs and concrete details in child docs
- Prefer direct bullets with explicit names
- Do not duplicate rules across many files unless each scope needs a local version
- Delete stale notes instead of explaining history
- Trim obvious statements, repeated rules, misplaced detail, and warnings for risks that no longer exist

## Closeout

1. Re-check changed paths against the DOX chain
2. Update nearest owning docs and any affected parents or children
3. Refresh every affected Child DOX Index
4. Remove stale or contradictory text
5. Run existing verification when relevant
6. Report any docs intentionally left unchanged and why

## Project

- Octo is a FastAPI service that accepts media URLs, embeds the media with local HuggingFace models, and stores vectors in Qdrant alongside relational data in Postgres
- Current focus: recipe scraping and SLM parsing, Instagram reels only, exposed to other services (the user's DRF recipe app) as `/api/recipes` with webhook delivery (contract in `docs/recipe-api.md`). Every new pipeline or model is judged on t (parse time) and q (parse quality); see `docs/recipe-goal.md`
- Python 3.13, managed with `uv`; run everything as `uv run python -m src.<module>` (or `cli.<script>` for hand-run scripts) from the repository root; the root `Makefile` follows the naming of the user's other backend projects (`make` alone lists targets): `make up` starts the `postgres`, `qdrant` and `telegram-bot-api` compose services detached, then runs the API and the Telegram bot locally (`src.main` binds `localhost:8123`, while `make smoke` and the compose `app` use `:8000`); `make down`/`restart`/`logs [service=]`/`ps` wrap compose; `make migrate` / `make migration name=<slug> [rev=<id>]` wrap Alembic; `make admin [args="..."]` upserts the admin user (`cli.postgres`); `make seed [file=<path>] [args="..."]` inserts the seed post urls as `PENDING` for that user (`cli.seeder`, run `make admin` first); `make run name=<config|keyword> (urls="<u1>,<u2>" | file=<path or seeds/ file name>) [args="--force-av"]` parses reels with a named config from `pipeline-configs.yaml` (`cli.recipe_run`); `make webhook-sink [args="--port 9000 --status 204"]` prints recipe webhooks from the local API and checks their signature (`cli.recipe_webhook_sink`); `make format-recipe folder=<name>` renders `temp/recipes/parsed/<name>/*.json` as Markdown into `temp/recipes/cleaned/<name>/` (`cli.recipe_format`); `make smoke` curls `/health`; `make db-shell` opens psql; `make db-reset [store=pg|qdrant]` deletes stored data (both stores when unset), restarts the service(s) and re-runs `alembic upgrade head`; `make cli <instagram|instagram_graphql|threads|link|youtube> "<url>" [args="--out raw.json"]` runs the matching scraper script (`instagram` → `cli.instagram_html`, `link` → `cli.link_scraper`, the `LinkScraper` entry point) (quote the url). Make variables are lowercase (`args`, `name`, `file`, `urls`, `folder`, `store`, `service`)
- Runtime config comes from `.env` via pydantic-settings. `HF_AUTH_TOKEN`, `SECRET_KEY`, `ALGORITHM` and `ACCESS_TOKEN_EXPIRE_MINUTES` have no defaults, so any import of `src.settings` fails without all four. `RECIPE_API_KEY` (callers' `X-API-Key`; unset → recipe routes 503) and `RECIPE_WEBHOOK_SECRET` (webhook HMAC; unset → unsigned) are optional, and so are the Telegram settings (`TELEGRAM_BOT_TOKEN`; `TELEGRAM_API_ID`/`TELEGRAM_API_HASH`, which only the `telegram-bot-api` container reads, via compose interpolation). Never commit `.env` or print secrets
- `docker compose up --build` brings up four services: `app` (`:8000`, bind mounts `./telegram_data` and `./media_data`), `postgres` (host `:5555` → container `:5432`), `qdrant` (`:6333`/`:6334`), and `telegram-bot-api` (the local Bot API server in `--local` mode, `127.0.0.1:8081`, its per-bot folder's contents bind-mounted to `./telegram_data`, so the token is never a host folder name)
- Postgres schema lives in `src/db/postgres/models.py` and changes only through Alembic revisions under `alembic/versions/<year>/<month>/`
- Downloaded models live in `MODELS_PATH` (`<repo>/models`), Qdrant data in `./qdrant_data`, Bot API server files in `./telegram_data` (`TELEGRAM_FILES_PATH`), stored media (originals + thumbnails, `src/db/storage`) in `./media_data` (`MEDIA_DIR_PATH`), and per-request scratch files in `TEMP_DIR_PATH` (`<repo>/temp`); never version any of them. `./media_data` is the media library itself, not a cache: never delete it to free space
- The main env pins `transformers>=5.18` and `sentence-transformers>=6.1` for EmbeddingGemma 2, the service's embedding model; `torchcodec` stays uninstalled (see `src/embedders/AGENTS.md`)
- Recipe-parser models never run on this machine: ASR, OCR and SLM are served by llama-swap on the GPU PC (`LLAMA_SWAP_URL`, see `docs/remote-slm-setup.md`), so there are no local inference dependencies for them
- Cosmos-Embed1 only loads on transformers 4.x, so it runs only from a separate, gitignored `.venv-cosmos`: `uv venv .venv-cosmos --python 3.13`, then `uv pip install --python .venv-cosmos -r pyproject.toml --override <(printf 'transformers>=4.51,<5\nsentence-transformers>=5.6,<6\n')`, then `.venv-cosmos/bin/python -m cli.nvidia_cosmos`. Never install those overrides into `.venv`
- The project is early-stage: `README.md` is empty, no test runner, type checker, or CI exists. Do not cite checks that are not configured
- Formatting is the user's global `pyfmt` (`~/.local/bin/pyfmt`, not in the repo): run `pyfmt src alembic cli` from the repo root (`pyfmt --check ...` reports without writing). It runs `ruff check --fix`, then `ruff format` with a trailing-comma pass so any call or signature with more than two parameters goes one per line. Settings come from `pyproject.toml` (`[tool.ruff]`: 100 cols, double quotes, `skip-magic-trailing-comma = false`, which pyfmt needs); `--fix` is limited to import sorting and unused-import removal (`I`, `F401`). Do not reintroduce yapf or run bare `ruff format`
- `.idea/` is JetBrains state, not project material; leave it alone
- `legacy_gcs/` (gitignored) is the user's obstore `GCSStore` code from another project, kept as reference for a future GCS backend (`src/db/storage/AGENTS.md`); never import or edit it

## User Preferences

When the user requests a durable behavior change, record it here or in the relevant child AGENTS.md

- Supported content languages are English and Ukrainian only; never add Russian handling (keywords, prompts, language hints). Ukrainian is accepted as input, but extracted structured output (e.g. recipes) is always English
- Keep scraped media under `temp/` and reuse it; never delete downloaded test data, and never re-scrape what is already on disk (avoids IP blocks)

## Child DOX Index

- `src/AGENTS.md` — all application code: FastAPI entrypoint, settings, and the `api`/`db`/`embedders`/`link_scrapers`/`recipe_module`/`services`/`telegram`/`utils` packages below it
- `alembic/AGENTS.md` — Postgres migration environment, revision layout, and the generate/apply workflow
- `cli/AGENTS.md` — every hand-run CLI and smoke-test script; CLI entrypoints never live in `src`
- `seeds/AGENTS.md` — post url lists read by the seeder and the recipe benchmark
- `postman/AGENTS.md` — Postman collection + local environment for every endpoint, with automatic JWT login/refresh
- Root owns packaging (`pyproject.toml`, `uv.lock`), the `Makefile` (dev shortcuts), `pipeline-configs.yaml` (named recipe-parser pipeline configs for `make run`; format and loader in `src/recipe_module`), containerization (`Dockerfile`, `docker-compose.yml`, `.dockerignore`), `rsync_exclude.txt` (files/dirs excluded when syncing the repo to a hosting server), `alembic.ini`, ignore files, `README.md`, and `docs/` (`recipe-goal.md`: project focus (Instagram-reel recipe scraping + SLM parsing), the two target variables t (parse time) and q (parse quality), and the plan to define them deterministically before building the benchmark; `current-state.md`: recipe parser status, GPU PC state, next steps; `models-benchmarks.md`: the record of every tested ASR/OCR/SLM model (results, recommendations, reviewed-but-untested models) — add each newly tested or reviewed model here; `remote-slm-setup.md`: end-to-end setup and usage of the remote-only recipe parser: the GPU PC's llama-swap (systemd service, ufw, suspend, whisper.cpp ASR, VLM OCR, SLMs) called from the Mac over the LAN, pipelines, troubleshooting; `llama-swap-handoff.md`: self-contained handoff for reaching llama-swap from another project (LAN access, systemd/ufw setup, verbatim live model config, per-model reasoning/thinking controls (`reasoning_effort` levels, `enable_thinking`, thinking budgets), drop-in stdlib client, API calls, troubleshooting); `telegram-bot-handoff.md`: design handoff for a private Telegram bot entry point (uploads, links, search, Mini App gallery) and the lasting media storage Octo needs for it: decisions, the work list and progress (uploads, albums, links and retry done in `src/telegram/`; search in the bot, shared view, Mini App gallery and remote backup not started); `todo.md`: work the user asked for that has not started yet (now: nothing); `recipe-api.md`: the `/api/recipes` integration contract for other services (API key, request/response, webhook payload, HMAC signature, retries, Django receiver snippet) — keep it in sync with the routes and `RecipeWebhookPayload`; `inkling-gguf-fix.md`: patching Unsloth Inkling 2 Mini GGUFs for llama.cpp; `inkling-model-summary.md`: Inkling results and comparison with other models; `port-discovery-dashboard.md`: port discovery/allocation principles, open-source tools/libraries, prototype script, and architecture blueprint for a future unified Tailscale apps dashboard; `mac-server-setup.md`: one-time setup guide for hosting Octo on a headless MacBook over Tailscale Serve + Colima + `tmux` (with optional `launchd` plist); `deploy-loop.md`: day-to-day `rsync` + `tmux` update loop and `.env.server` deploy cheat sheet)

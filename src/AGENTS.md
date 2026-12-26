# src DOX

## Purpose

- All runtime application code for Octo: a FastAPI ingestion service that turns submitted media into embeddings and stores them in vector and relational databases

## Ownership

- Owns `main.py` (FastAPI app, `lifespan` that publishes `services_lifespan`, error handlers, uvicorn entrypoint), `settings.py` (`MainSettings`, `DBSettings`, `LOG_ID`) and `enums.py` (shared `StrEnum`s, e.g. `Platform`; `Platform.YOUTUBE` exists for `ScraperStatusError` only and `Platform.TELEGRAM` for bot uploads (`telegram://` urls); `LinkScraper.classify_platform` returns neither, so `/save` rejects both. `StorageBackend` (`local`/`gdrive`) names where a `media_files` row's bytes live)
- Owns cross-package conventions listed below; delegates domain detail to `api/`, `db/`, `embedders/`, `link_scrapers/`, `recipe_module`, `services/`, `telegram/`, `utils/`

## Local Contracts

- `main.py` registers `src.api.middleware.trace_requests`; its first log line calls `src.utils.order.get_log_id()`, which binds a fresh `LOG_ID` for the request, so every log line, background task and offloaded thread of that request shares it
- `src` is an import package rooted at the repository root: always use absolute imports (`from src.utils.logs import LoggerMixin`), never relative
- Modules are importable from the repository root with no `sys.path` manipulation. No CLI `main()`, `argparse` or `__main__` blocks here except the server entrypoint in `main.py`; hand-run scripts go in `cli/` (see `cli/AGENTS.md`)
- Configuration comes from pydantic-settings classes reading `.env`; secrets are never hardcoded. `MainSettings` has no defaults for `HF_AUTH_TOKEN`, `SECRET_KEY`, `ALGORITHM` and `ACCESS_TOKEN_EXPIRE_MINUTES`, so importing `src.settings` fails without a `.env` supplying all four. Every `TELEGRAM_*` setting is optional: no `TELEGRAM_BOT_TOKEN` means no bot; `TELEGRAM_API_URL` points at the local Bot API server, and `TELEGRAM_FILES_PATH` is the host path of that server's `/var/lib/telegram-bot-api/<token>`, so `getFile` paths are read by replacing that whole prefix, token included; never log a `getFile` path before that
- `MODELS_PATH` (default `<repo>/models`) is the only on-disk model cache location; resolve paths through `src.utils.order.get_model_path`. Scratch files go under `TEMP_DIR_PATH` (`<repo>/temp`, gitignored); `INSTAGRAM_TEMP_DIR_PATH` (`temp/instagram`), `THREADS_TEMP_DIR_PATH` (`temp/threads`) and `YOUTUBE_TEMP_DIR_PATH` (`temp/youtube`) are the per-platform scratch subfolders; `RECIPES_TEMP_DIR_PATH` (`temp/recipes`) holds recipe-benchmark media, stage caches and runs. Lasting media (originals + thumbnails) lives in `db_settings.MEDIA_DIR_PATH` (`<repo>/media_data`), written only through `src.db.storage`
- Layering: entry points (`api/`, `telegram/`) → `services/` (all business logic) → `db/`, `embedders/`, `link_scrapers/`, `recipe_module`, `utils/`. Lower layers never import `src.api` or `src.telegram`; services never import `fastapi`
- `main.py` declares no routes: it includes `src.api.router.main_router` and calls `src.api.errors.register_error_handlers`
- `src.services.lifespan.services_lifespan` is the single owner of every connection (an `AsyncExitStack`, unwinding in reverse on any failure, including one raised out of `yield`); `main.py`'s `lifespan` enters it and publishes one entry, `app.state.services` (`OctoServices`), then resumes interrupted tasks and runs the Telegram bot. Every other entry point enters the same CM or receives the same `OctoServices`. Datastore packages must expose an async CM to enter there, never a connected client at import time
- Logging goes through `src.utils.logs`, never `print` or bare `logging`
- New dependencies must be added to `pyproject.toml`; `transformers>=5.18` (4.x only in `.venv-cosmos`) and `torchcodec` must stay uninstalled (reasons in `embedders/AGENTS.md`); the torchcodec rule binds `recipe_module` too. Apple-only packages (mlx-lm, mlx-vlm, mlx-whisper) live in the darwin-marked `mlx` dependency group and are imported lazily

## Work Guidance

- `OctoServices.embedder` is the one `OmniPipeline.EMBEDDER` (EmbeddingGemma 2) manager, loaded via `asyncio.to_thread` during startup and unloaded on shutdown; startup therefore takes seconds and downloads the model on first boot
- Async is the default for I/O (asyncpg, SQLAlchemy async, `AsyncQdrantClient`, aiohttp, aiofiles); model loading and inference in `embedders/` is synchronous and blocking, so services offload it with `asyncio.to_thread`
- `src.api.routes.auth` issues JWTs at `POST /auth/token` (via `src.api.auth.auth_manager.AuthManager`); `src.api.auth.dependencies.get_current_user` decodes the bearer token and loads the user, so `CurrentUserDep` routes require a token. The service-to-service `/api/recipes` routes use `X-API-Key` instead (`src.api.auth.api_key`)

## Verification

- `docker compose up --build` starts the API on `:8000` with Postgres and Qdrant; `GET /health` must return `{"ok": true}`
- No test runner or type checker is configured; format and lint-fix with `pyfmt src` (formatter rules in the root `AGENTS.md`)

## Child DOX Index

- `api/AGENTS.md` — HTTP surface: `router.py` (the one mounted router), request/response models, auth mechanisms, FastAPI dependencies; delegates every endpoint to `api/routes/AGENTS.md`
- `db/AGENTS.md` — shared datastore rules; delegates to `db/postgres/AGENTS.md`, `db/qdrant/AGENTS.md` and `db/storage/AGENTS.md` (obstore media store)
- `embedders/AGENTS.md` — embedding model registry, backend managers, manual model checks
- `link_scrapers/AGENTS.md` — resolving social-media URLs (Instagram, Threads; standalone YouTube scraper) to fetchable media
- `recipe_module` — cooking reel → English recipe JSON (served over HTTP by `recipe_module/recipe_jobs.py` + `api/routes/recipes.py`), every model on the GPU PC's llama-swap; layered into `recipe/` (schema, caption gate, prompts, JSON validation), `../models_` (llama-swap client + role wrappers), `stages/`, `pipelines/`, `reels/` (reel cache) and `bench/`, each with its own `AGENTS.md`
- `services/AGENTS.md` — the use-case layer every entry point calls: `services_lifespan`/`OctoServices`, `ServiceError`s, domain `schemas`, `use_cases/` (`PostService`, `SearchService`, `TaskService`, `RecipeService`, `UserService`, `MediaService`, `UploadService`), `pipelines/` (`OmniPipeline` + loaders), and `runtime/` (`BackgroundRunner`, `telegram_client`)
- `telegram/AGENTS.md` — the Telegram bot: polling inside the app, uploads, albums, links, outcome reports, Retry
- `utils/AGENTS.md` — logging, type annotations, download, video and media-file (probe, thumbnail, HEIC) helpers

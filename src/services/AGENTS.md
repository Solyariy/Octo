# src/services DOX

## Purpose

- The use-case layer for every entry point (`src/api/`, `src/telegram/`). Every piece of business logic lives here, so an entry point only maps its input to one service call and the result or `ServiceError` back to its output

## Ownership

- `lifespan.py` — `OctoServices` (frozen dataclass: `posts`, `search`, `tasks`, `recipes`, `users`, `media`, `uploads`, plus raw `bot` (None without a token), `pg_manager`, `aiohttp_client`, `embedder`) and `services_lifespan()`, the async CM that owns every connection and yields it
- `errors.py` — `ServiceError` → `NotFoundError`, `ConflictError`, `InvalidInputError`, `UnauthorizedError`; `str(error)` is the user-facing message
- `schemas.py` — domain inputs and outputs shared by entry points: `InputPost` (url validated by `LinkScraper.classify_platform`, computed `platform`; also used by `PostgresManager.insert_posts_bulk` and `cli.seeder`), `SearchHit`, `PipelineConfigInfo`, `PipelineStage`, `ProcessingAccepted`, `UploadResult`/`UploadState`, `RecipeParseAccepted`, `RecipeWebhookPayload` (public contract in `docs/recipe-api.md`)
- Delegates use-case services to `use_cases/`, ingestion processing to `pipelines/`, and lifespan-owned runtime helpers to `runtime/`

## Local Contracts

- Nothing here imports `fastapi`, `starlette`, `src.api` or `src.telegram`. Services raise only `ServiceError` subclasses for expected failures; each entry point translates them (`src.api.errors` → 404/409/422/401). Keep the messages: they are the HTTP `detail` strings
- Internal layering: `runtime/` is a leaf (imports only `src.settings`/`src.utils`); `errors.py` and `schemas.py` are shared contracts; `use_cases/` and `pipelines/` build on them; `lifespan.py` is the single composition root wiring everything together
- `services_lifespan` enters, in order, Postgres, Qdrant (+ `init_qdrant_collections`), the aiohttp session, the media store (`media_store_lifespan`), the Telegram client (`telegram_bot_lifespan`), the embedder (load in a thread, `unload` on exit), the `BackgroundRunner`, then the `RecipeParseWorker` (`src.recipe_module.recipe_jobs`), so on exit the worker stops and the runner drains before any client closes. It builds one `PostgresManager`, one `QdrantManager` and one `StorageManager` (stateless) and every service shares them. Entry points never build clients, managers or services themselves
- `request_id`s come from `src.utils.order.get_log_id()` inside the service, so each entry point must bind a fresh `LOG_ID` per request or update (the API middleware and Telegram middleware do)
- Model use is serialised by `src.embedders.locks.EMBED_LOCK`, shared by `OmniPipeline` and `SearchService`. Never build or unload a manager here; never use an `asyncio.Semaphore` (see `src/db/postgres/AGENTS.md`)

## Work Guidance

- A new use case is a method on the owning service in `use_cases/` (or a new `<area>.py` service wired into `OctoServices`), then a thin adapter in each entry point
- A new ingestion source is a loader under `pipelines/loaders/`; a new multi-step flow gets its own module under `pipelines/` and takes its clients from `services_lifespan`

## Verification

- Recipe API: set `RECIPE_API_KEY`/`RECIPE_WEBHOOK_SECRET`, `make up` + `make webhook-sink`, then `POST /api/recipes/parse` with `callback_url=http://localhost:9000/octo-webhook`: the sink must print a payload with `signature=valid`, and `GET /api/recipes/parse/{job_id}` must show `webhook_status: delivered`
- `make up`, `POST /save`, then `POST /process/all` and grep the server log for the returned `log_id`: every stage must appear under it, and `psql` must show no `in_process` rows once `Pipeline finished` is logged

## Child DOX Index

- `use_cases/AGENTS.md` — the seven use-case services wired into `OctoServices`: `PostService`, `SearchService`, `TaskService`, `RecipeService`, `UserService`, `MediaService`, `UploadService`
- `pipelines/AGENTS.md` — `OmniPipeline`, `PipelineStages`/`PostJob`, and source loaders (`loaders/link.py`, `loaders/telegram.py`)
- `runtime/AGENTS.md` — lifespan-owned runtime plumbing: `BackgroundRunner` and `telegram_client` (`Bot` lifespan + local file fetcher)

# src/services DOX

## Purpose

- The use-case layer for every entry point: the API routes and the Telegram bot. Every piece of business logic (save, process, search, tasks, recipe jobs, user lookup) lives here, so an entry point only maps its input to one service call and the result or `ServiceError` back to its output

## Ownership

- `container.py` — `OctoServices` (frozen dataclass: `posts`, `search`, `tasks`, `recipes`, `users`, `media`, `uploads`, plus the raw `bot` (None without a token), `pg_manager`, `aiohttp_client`, `embedder`) and `services_lifespan()`, the async CM that owns every connection and yields it
- `posts.py` `PostService` (`save`, `process_pending`, `process`, `start_task`, `on_task_finished`, `resume_interrupted`, `get`) · `search.py` `SearchService` (`search`, `SEARCH_MAX_DEPTH` = 1000) · `tasks.py` `TaskService` (`list_tasks`, `get_detail`, `retry`) · `recipes.py` `RecipeService` (`list_configs`, `queue_parse`, `get_job`) · `users.py` `UserService` (`by_tg_id`, the bot's allowlist) · `media.py` `MediaService` (`store`, `list_for_post`, `local_path`, `thumb_path`, `delete_for_post`) · `uploads.py` `UploadService` (`submit_files`, `submit_link`, `retry`: what the bot does with a message)
- `errors.py` — `ServiceError` → `NotFoundError`, `ConflictError`, `InvalidInputError`, `UnauthorizedError`; `str(error)` is the user-facing message
- `background.py` — `BackgroundRunner` (`spawn`, `running()` CM that drains for `BACKGROUND_DRAIN_S` = 30 s, then cancels)
- `omni_pipeline.py` — `OmniPipeline`: load → embed → store → finalize for posts already claimed as `IN_PROCESS`; built once by `PostService`
- `link_loader.py` — `LinkLoader`: scrape → download → save for Instagram/Threads posts, ending with `posts.loaded_at` set. A new source is another loader that `OmniPipeline.run` calls for its posts
- `telegram_loader.py` — `TelegramLoader`: `getFile` → check it opens → store, for posts sent to the bot
- `telegram_client.py` — `telegram_bot_lifespan` (the `Bot`, on the local Bot API server), `fetch_telegram_file`, `without_token`
- `pipeline_stages.py` — `PipelineStages`, the base of the pipeline and its loaders: `_stage` (span logging, stage-wide failure), `_active`, `_fail`
- `recipe_jobs.py` — `RecipeParseWorker`: the single task (`running()` CM, `wake()`) that runs `recipe_parses` jobs one at a time
- `recipe_webhook.py` — `build_payload`, `sign` (HMAC-SHA256 with `RECIPE_WEBHOOK_SECRET`), `deliver_webhook` (never raises, returns `WebhookOutcome`), header names `X-Octo-Signature` / `X-Octo-Job-Id`
- `schemas.py` — domain inputs and outputs shared by entry points: `InputPost` (url validated by `LinkScraper.classify_platform`, computed `platform`; also used by `PostgresManager.insert_posts_bulk` and `cli.seeder`), `SearchHit`, `PipelineConfigInfo`, `ProcessingAccepted`, `UploadResult`/`UploadState`, `RecipeParseAccepted`, `RecipeWebhookPayload` (its fields are the public contract in `docs/recipe-api.md`); pipeline internals `PipelineStage`, `PostJob`

## Local Contracts

- Nothing here imports `fastapi`, `starlette` or `src.api`. Services raise only `ServiceError` subclasses for expected failures; each entry point translates them (`src.api.errors` → 404/409/422/401). Keep the messages: they are the HTTP `detail` strings
- `services_lifespan` enters, in order, Postgres, Qdrant (+ `init_qdrant_collections`), the aiohttp session, the media store (`media_store_lifespan`), the Telegram client (`telegram_bot_lifespan`), the embedder (load in a thread, `unload` on exit), the `BackgroundRunner`, then the `RecipeParseWorker`, so on exit the worker stops and the runner drains before any client closes. It builds one `PostgresManager`, one `QdrantManager` and one `StorageManager` (stateless) and every service shares them. Entry points never build clients, managers or services themselves
- Background work goes through `BackgroundRunner.spawn`, never FastAPI `BackgroundTasks` or a bare `create_task`: the runner holds strong references and drains at shutdown. `create_task` copies contextvars, so spawned work keeps the caller's `LOG_ID`. A pipeline cut off at the drain deadline leaves its posts `IN_PROCESS` for `resume_interrupted`
- `request_id`s come from `src.utils.order.get_log_id()` inside the service, so each entry point must bind a fresh `LOG_ID` per request or update (the API middleware does)
- Storage first: everything a post has (`posts.text`, `media_files`) is stored before anything is embedded, and embedding reads only what is stored. `posts.loaded_at` marks that; a loaded post skips straight to embedding, so a retry after an embedding failure never contacts the platform
- `OmniPipeline` stage order is fixed; 1–3 are `LinkLoader`, for posts without `loaded_at`:
  1. `scrape`: `LinkScraper.scrap_bulk` (built with the pipeline's `pg_manager`). A platform that raised `ScraperStatusError` has its remaining posts fail as `aborted: …` without a request.
  2. `download`: `download_and_save_file` into an `aiofiles` `TemporaryDirectory` under `TEMP_DIR_PATH`, deleted once the posts are saved.
  3. `save`: per post, `MediaService.delete_for_post` (leftovers of a killed run), images renamed after their real format (Instagram serves JPEGs under `.png` urls), `MediaService.store` for each file, then `mark_post_loaded`.
  4. `embed`: one `asyncio.to_thread` call to `OmniEmbeddingManager.encode_inputs` per post, so a broken file fails only its post and searches get `EMBED_LOCK` between posts.
  5. `store`: one `QdrantManager.upsert_vectors` into `get_collection(GEMMA2_OMNI)`, each vector stamped with its post's `created_at`.
  6. `PostgresManager.finish_task`: post statuses, per-task outcomes (`stage`, `error`) and the task counts.
- One vector per item: the caption (`text`, `media_index` 0), every image and every video. `media_index` counts images and videos together, in the post's order. Posts with no text and no media fail at `scrape` as `empty_post`
- Link posts load all or nothing: one failed file fails the post, and nothing of it stays stored; a retry scrapes it again
- Telegram posts load file by file: files already in `media_files` are skipped, each failure is written to `posts.source_data.files[i].error`, and the rest are stored, embedded and searchable while the post ends `FAILED` at `download` (`PostJob.incomplete`), so a retry fetches only what is missing. The Telegram copy is deleted once stored; for about a second after that `getFile` still returns the old path, which `fetch_telegram_file` waits out
- One album = one post. Its url hashes the files' `file_unique_id`s, so the same files sent again are a duplicate; an item arriving after its album was saved joins that post through `media_group_id`, waiting while it is `IN_PROCESS`
- `PostService.on_task_finished` listeners run after every task, whoever started it; add them before `resume_interrupted`
- Failure is per post: a post stops at its first failed stage; an exception escaping a stage fails every post still active. `run()` raises only on cancellation; otherwise every claimed post ends `SUCCESS` or `FAILED` with its stage and `describe_error` text in `task_posts`
- `src.main` calls `PostService.resume_interrupted` at startup, before the bot polls and requests are served: every task left `IN_PROCESS` runs again under its original `log_id`, up to `MAX_RESUMES` (3) restarts, then its posts fail at `finalize` and can be retried. It assumes no other process is running tasks: never run two instances (e.g. `make up` and the compose `app`) on one database
- `MediaService.store(post, modality, media_index, source)`: images and videos only (`InvalidInputError` otherwise or when `source` is missing); probe + thumbnail run in one `asyncio.to_thread` and a failure there only leaves width/height/duration/thumb empty; the object and thumbnail are put first, then `upsert_media_file`, and a failed DB write deletes the new objects the old row does not use. Storing the same `media_index` again reuses its row; objects left under an old suffix are deleted. `remove_source=True` unlinks the source only after the row is committed. `delete_for_post` deletes rows, then objects
- Model use is serialised by `src.embedders.locks.EMBED_LOCK`, shared by `OmniPipeline` and `SearchService`. Never build or unload a manager here; never use an `asyncio.Semaphore` (see `db/postgres/AGENTS.md`)
- Logging via `LoggerMixin`: each pipeline stage logs `Stage started` / `Stage finished` (`active_posts`, `failed_in_stage`, `duration_ms`), each failed post `Post failed`, and the run ends with `Pipeline finished`
- Recipe worker: jobs run strictly one at a time (llama-swap holds one model). Startup re-queues `IN_PROCESS` jobs and re-sends `pending` webhooks. Each job runs in a fresh `contextvars.Context` with its own `log_id`. Per job: unless `force`, reuse the latest `SUCCESS` row with the same `shortcode` + `config` + `force_av` → else `prepare_reel` → `find_pipeline_config(config).config.build()` (cached by kind + models) → `pipeline.parse` in a thread. `recipe is None` → `FAILED` `no_recipe`; any exception → `FAILED`. Every finished job gets a webhook, retried on non-2xx/timeouts (`RECIPE_WEBHOOK_ATTEMPTS`); a `failed` delivery is not retried later

## Work Guidance

- A new use case is a method on the owning service (or a new `<area>.py` service wired into `OctoServices`), then a thin adapter in each entry point
- New multi-step flows get their own module with their own stage enum, and take their clients from `services_lifespan`

## Verification

- Recipe API: set `RECIPE_API_KEY`/`RECIPE_WEBHOOK_SECRET`, `make up` + `make webhook-sink`, then `POST /api/recipes/parse` with `callback_url=http://localhost:9000/octo-webhook`: the sink must print a payload with `signature=valid`, and `GET /api/recipes/parse/{job_id}` must show `webhook_status: delivered`
- `make up`, `POST /save`, then `POST /process/all` and grep the server log for the returned `log_id`: every stage must appear under it, and `psql` must show no `in_process` rows once `Pipeline finished` is logged

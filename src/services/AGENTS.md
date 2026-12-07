# src/services DOX

## Purpose

- Multi-step flows that combine scrapers, downloads, embedders, parsers and datastores: `OmniPipeline` (post processing behind `POST /process/all`) and `RecipeParseWorker` (recipe jobs behind `/api/recipes`)

## Ownership

- `omni_pipeline.py` — `OmniPipeline`: scrape → download → embed → store → finalize for posts already claimed as `IN_PROCESS`; takes the app-scoped embedder from the route (`EmbedderDep`)
- `recipe_jobs.py` — `RecipeParseWorker`: the single lifespan-owned task (`running()` CM, `wake()`) that runs `recipe_parses` jobs one at a time
- `recipe_webhook.py` — `build_payload`, `sign` (HMAC-SHA256 with `RECIPE_WEBHOOK_SECRET`), `deliver_webhook` (never raises, returns `WebhookOutcome`), header names `X-Octo-Signature` / `X-Octo-Job-Id`
- `schemas.py` — `PipelineStage`, `EmbeddingItem`, `PostJob` (per-post state), `ProcessingAccepted` (the `/process/all` response model), `RecipeParseAccepted` and `RecipeWebhookPayload` (the webhook body; its fields are the public contract in `docs/recipe-api.md`)

## Local Contracts

- Stage order is fixed:
  1. `LinkScraper.scrap_bulk` (built with the pipeline's `pg_manager`). A platform that raised `ScraperStatusError` has its remaining posts fail as `aborted: …` without a request.
  2. `download_and_save_file` into an `aiofiles` `TemporaryDirectory` under `TEMP_DIR_PATH`, deleted after embedding.
  3. One `asyncio.to_thread` call to the injected `OmniEmbeddingManager.encode_inputs` with every item of every active post.
  4. One `QdrantManager.upsert_vectors` into `get_collection(GEMMA2_OMNI)`, each vector stamped with its post's `created_at`.
  5. `PostgresManager.finish_task`: post statuses, per-task outcomes (`stage`, `error`) and the task counts.
- One vector per item: the caption (`text`, `media_index` 0), every image and every video. Posts with no text and no media fail at `scrape` as `empty_post`
- Failure is per post: a post stops at its first failed stage (any failed download fails the whole post) and the rest continue. An exception escaping a stage fails every post still active at that stage
- `run(task_id, posts, user_info)` processes one claimed task. Every claimed post ends `SUCCESS` (vectors stored) or `FAILED` with its failed stage and `_describe`d error (`src.utils.basic.describe_error`: `Type: message`; tenacity `RetryError`s are unwrapped to the last attempt's cause) stored in `task_posts`; `_finalize` runs in `finally`. `run()` never raises, because it runs as a background task
- Model use is serialised by `src.embedders.locks.EMBED_LOCK`, shared with `GET /search`, so a search waits while a batch encodes. Never build or unload a manager here; never use an `asyncio.Semaphore` (see `db/postgres/AGENTS.md`)
- Classes log via `LoggerMixin`. Each stage logs `Stage started` / `Stage finished` with `active_posts`, `failed_in_stage` and `duration_ms`. Each failed post logs `Post failed` with `post_id`, `url`, `platform`, `stage` and `reason`. The run ends with a `Pipeline finished` summary. All lines carry the request's `log_id`, which the background task and `to_thread` inherit

- Recipe worker: jobs run strictly one at a time (llama-swap holds one model), never concurrently and never via `BackgroundTasks`. Startup re-queues `IN_PROCESS` jobs (left by a stopped process) and re-sends webhooks still `pending`. Loop: clear the wake event, claim the oldest `PENDING` job, else wait for `wake()` or `RECIPE_WORKER_POLL_S`. Each job runs in a fresh `contextvars.Context`, so it gets its own `log_id`; its logs carry `job_id` and the submitting `request_id`
- Per job: unless `force`, reuse the latest `SUCCESS` row with the same `shortcode` + `config` + `force_av` (`reused_from` set) → else `prepare_reel` (disk cache; scrapes only a missing reel) → `find_pipeline_config(config).config.build()` (YAML re-read per job, built pipelines cached by kind + models, never unloaded; llama-swap `ttl` does that) → `pipeline.parse` in `asyncio.to_thread`. `recipe is None` ends `FAILED` with `no_recipe`; any exception ends `FAILED` with `describe_error`. Every finished job gets a webhook, success or not
- Webhooks: POST `RecipeWebhookPayload` JSON, retried on non-2xx, timeouts and connection errors (`RECIPE_WEBHOOK_ATTEMPTS`, exponential backoff); the outcome goes to `webhook_status`/`webhook_attempts`/`webhook_error`. A `failed` delivery is not retried later; callers poll `GET /api/recipes/parse/{job_id}`

## Work Guidance

- New flows go in their own module here with their own stage enum, and get their dependencies injected from the route (managers, `aiohttp` session); never build clients here

## Verification

- Recipe API: set `RECIPE_API_KEY`/`RECIPE_WEBHOOK_SECRET`, `make up` + `make webhook-sink`, then `POST /api/recipes/parse` with `callback_url=http://localhost:9000/octo-webhook`: the sink must print a payload with `signature=valid`, and `GET /api/recipes/parse/{job_id}` must show `webhook_status: delivered`
- `make up`, `POST /save`, then `POST /process/all` and grep the server log for the returned `log_id` (also the `X-Request-ID` response header): every stage must appear, and `psql` must show no `in_process` rows once `Pipeline finished` is logged

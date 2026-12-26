# src/services/use_cases DOX

## Purpose

- The business-logic services wired into `OctoServices`, one module per domain area, called directly by HTTP routes (`src/api/`) and Telegram handlers (`src/telegram/`)

## Ownership

- `posts.py` — `PostService` (`save`, `process_pending`, `process`, `start_task`, `on_task_finished`, `resume_interrupted`, `get`), `POST_NOT_FOUND`, `MAX_RESUMES` (3)
- `search.py` — `SearchService` (`search`, `SEARCH_MAX_DEPTH` = 1000)
- `tasks.py` — `TaskService` (`list_tasks`, `get_detail`, `retry`), `TASK_NOT_FOUND`
- `recipes.py` — `RecipeService` (`list_configs`, `queue_parse`, `get_job`)
- `users.py` — `UserService` (`by_tg_id`, the bot's allowlist)
- `media.py` — `MediaService` (`store`, `list_for_post`, `local_path`, `thumb_path`, `delete_for_post`)
- `uploads.py` — `UploadService` (`submit_files`, `submit_link`, `retry`, `upload_url`: what the bot does with a message)

## Local Contracts

- `PostService` builds one `OmniPipeline` and runs tasks via `BackgroundRunner.spawn`. `on_task_finished` listeners run after every task, whoever started it; register them before `resume_interrupted`
- `src.main` calls `PostService.resume_interrupted` at startup, before the bot polls and requests are served: every task left `IN_PROCESS` runs again under its original `log_id`, up to `MAX_RESUMES` (3) restarts, then its posts fail at `finalize` and can be retried. Assumes a single process on the database
- `MediaService.store(post, modality, media_index, source)`: images and videos only (`InvalidInputError` otherwise or when `source` is missing); probe + thumbnail run in one `asyncio.to_thread` and failures only leave those fields empty; objects are put before `upsert_media_file`, and a failed DB write deletes any newly written objects not used by the previous row. Re-storing the same `media_index` reuses its row and deletes stale suffix objects. `remove_source=True` unlinks `source` only after commit. `delete_for_post` deletes rows, then objects
- `UploadService`: one album = one post; `upload_url` hashes sorted `file_unique_id`s so resends dedupe; a late album item joins its post through `media_group_id`, waiting while it is `IN_PROCESS`
- `SearchService` embeds the query with `OmniPipeline.EMBEDDER` under `EMBED_LOCK` in a worker thread, ranks in Qdrant, and hydrates from Postgres
- `RecipeService` inserts `PENDING` `recipe_parses` jobs under the resolved config name from `pipeline-configs.yaml` and wakes `RecipeParseWorker` (`src.recipe_module.recipe_jobs`)

## Work Guidance

- Add new use-case methods to the owning service here, raising `ServiceError` subclasses for expected failures

## Verification

- Covered by the end-to-end checks in `../AGENTS.md`

## Child DOX Index

- None

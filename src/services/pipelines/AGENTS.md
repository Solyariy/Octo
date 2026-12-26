# src/services/pipelines DOX

## Purpose

- Multi-step post ingestion pipeline and its source-specific media loaders: takes claimed `IN_PROCESS` posts, puts their caption and media into lasting storage, embeds them, upserts vectors to Qdrant, and finalizes task/post statuses

## Ownership

- `omni.py` — `OmniPipeline`: load (`TelegramLoader`, `LinkLoader`) → embed → store → finalize; owns `EMBEDDER = EmbeddersEnum.GEMMA2_OMNI`
- `stages.py` — `PostJob` (per-post pipeline state) and `PipelineStages` (shared base of `OmniPipeline` and its loaders: `_stage` span logging and stage-wide failure handling, `_active`, `_fail`)
- `loaders/link.py` — `LinkLoader`: scrape → download → save for Instagram/Threads posts, ending with `posts.loaded_at` set
- `loaders/telegram.py` — `TelegramLoader` + `UnreadableFileError`: `getFile` → probe → store, file by file, for posts sent to the bot

## Local Contracts

- Storage first: everything a post has (`posts.text`, `media_files`) is stored before anything is embedded, and embedding reads only what is stored. `posts.loaded_at` marks that; a loaded post skips straight to embedding, so a retry after an embedding failure never contacts the platform
- `OmniPipeline` stage order is fixed; 1–3 are `LinkLoader` for link posts without `loaded_at`:
  1. `scrape`: `LinkScraper.scrap_bulk` (built with the pipeline's `pg_manager`). A platform that raised `ScraperStatusError` has its remaining posts fail as `aborted: …` without a request.
  2. `download`: `download_and_save_file` into an `aiofiles` `TemporaryDirectory` under `TEMP_DIR_PATH`, deleted once the posts are saved.
  3. `save`: per post, `MediaService.delete_for_post` (leftovers of a killed run), images renamed after their real format (Instagram serves JPEGs under `.png` urls), `MediaService.store` for each file, then `mark_post_loaded`.
  4. `embed`: one `asyncio.to_thread` call to `OmniEmbeddingManager.encode_inputs` per post under `EMBED_LOCK`, so a broken file fails only its post and searches get `EMBED_LOCK` between posts.
  5. `store`: one `QdrantManager.upsert_vectors` into `get_collection(GEMMA2_OMNI)`, each vector stamped with its post's `created_at`.
  6. `PostgresManager.finish_task`: post statuses, per-task outcomes (`stage`, `error`) and task counts.
- One vector per item: the caption (`text`, `media_index` 0), every image and every video (`media_index` counts images and videos together in post order). Posts with no text and no media fail at `scrape` as `empty_post`
- Link posts load all or nothing: one failed file fails the post, and nothing of it stays stored; a retry scrapes it again
- Telegram posts load file by file: files already in `media_files` are skipped, each failure is written to `posts.source_data.files[i].error`, and the rest are stored, embedded and searchable while the post ends `FAILED` at `download` (`PostJob.incomplete`), so a retry fetches only what is missing. Stored files delete their Telegram copy (`remove_source=True`)
- Failure is per post: a post stops at its first failed stage; an exception escaping a stage fails every post still active. `run()` raises only on cancellation (leaving posts `IN_PROCESS` for `PostService.resume_interrupted`); otherwise every claimed post ends `SUCCESS` or `FAILED` with its stage and `describe_error` text in `task_posts`
- Logging via `LoggerMixin`: each stage logs `Stage started` / `Stage finished` (`active_posts`, `failed_in_stage`, `duration_ms`), each failed post `Post failed`, and the run ends with `Pipeline finished`

## Work Guidance

- A new ingestion source is a new loader under `loaders/` subclassing `PipelineStages` that `OmniPipeline.run` dispatches to for its posts

## Verification

- Covered by the `POST /save` → `POST /process/all` check in `../AGENTS.md`

## Child DOX Index

- None

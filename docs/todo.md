# Octo TODO

Work the user has asked for that is not started yet. Remove an item once it is done; design detail lives in the linked doc.

## Keep every downloaded media file

- **Goal (user, 2026-12-19):** every media file Octo downloads stays in lasting local storage, so nothing is downloaded twice and the Telegram gallery can show link posts too (decision D6 in `docs/telegram-bot-handoff.md`).
- **Today:** `OmniPipeline._download` (`src/services/omni_pipeline.py`) writes images and videos into an `aiofiles` `TemporaryDirectory` under `TEMP_DIR_PATH` and deletes them after embedding. Only `posts` rows and Qdrant vectors remain.
- **Change:** in the download stage, keep each downloaded file with `MediaService.store` (object + thumbnail + `media_files` row) and embed from `MediaService.local_path`. Before downloading, reuse the post's stored `media_files` when they exist. A post whose download fails must leave nothing behind (`MediaService.delete_for_post`).
- **Ready:** `media_files`, `src/db/storage/` and `MediaService` exist. Option: stream each download straight into the store (`obstore.put_async` takes an async iterator, as `legacy_gcs/manager.py` does with `download_file_iter`) instead of writing a temp file first.
- **Out of scope:** the hand-run scraper CLIs (`download_reel`, Threads `download_media`) and the recipe parser's `RECIPES_TEMP_DIR_PATH/media/<shortcode>/` already keep their files under `temp/`. Leave them as they are unless asked.

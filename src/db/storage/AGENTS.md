# src/db/storage DOX

## Purpose

- Lasting media storage over obstore: originals and thumbnails of every stored image and video (Telegram uploads now, link-post downloads next, see `docs/todo.md`). Rows describing them live in Postgres `media_files`

## Ownership

- `init_db.py` — `build_media_store()` (obstore `LocalStore` rooted at `MEDIA_DIR_PATH`, `mkdir`, `automatic_cleanup`) and `media_store_lifespan()`, the async CM that yields it
- `models.py` — the key layout: `MediaRoot` (`media`, `thumbs`), `media_key(...)` → `media/<user_id>/<YYYY-MM of post created_at>/<post_id>_<modality>_<media_index:02d><suffix>`, `thumb_key(key)` → the same path under `thumbs/` with `.jpg`, `normalize_suffix` (lower-case, `.bin` fallback)
- `schemas.py` — `StoredObject` (`key`, `size`, `e_tag`)
- `manager.py` — `StorageManager`: `put` (file streamed or bytes; `overwrite=False` keeps an existing object), `head`, `exists`, `delete` (missing keys ignored), `local_path`, `backend` (`StorageBackend.LOCAL`)

## Local Contracts

- Settings: `MEDIA_DIR_PATH` in `db_settings` (default `<repo>/media_data`, gitignored, compose bind mount `./media_data:/app/media_data`). Never under `temp/`
- Keys are deterministic: storing the same post item again overwrites it in place. Modality is in the name because `media_index` restarts per modality
- obstore rejects keys with `..` or empty segments (`ValueError`); `local_path` checks the same, so a key can never leave the store root
- `put` never moves or deletes its source; removing the source is the caller's choice (`MediaService.store(remove_source=True)`)
- `LocalStore` rejects put `attributes` (`NotImplementedError`), so `put` sends `Content-Type` (`src.utils.media.guess_mime`) only to remote stores
- Missing objects raise the builtin `FileNotFoundError` from `LocalStore` and `obstore.exceptions.NotFoundError` from remote stores; catch both (`_MISSING`), never match on message text
- The manager raises on failure and never returns `None`; `src.services.media.MediaService` is its only caller
- `legacy_gcs/` at the repo root (gitignored, never imported) is the user's obstore `GCSStore` code from another project: reuse its link builder and credential settings when a GCS backend is added here; not its TTL bucket registry (bare `create_task`)

## Work Guidance

- A new backend is built in `init_db.py` and needs a `StorageBackend` member, a `backend` branch and a `local_path` answer (a download cache, or `NotImplementedError` with file responses switched to streaming)

## Verification

- Hand-run: store an image, a HEIC and a video through `MediaService` against the compose Postgres, then check the `media_files` rows, the files and thumbnails under `media_data/`, and that `delete_for_post` leaves no folders behind

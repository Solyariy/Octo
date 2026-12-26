# Telegram Bot + Media Storage: Handoff

*Date: 2026-12-18, updated 2026-12-26 · Purpose: plan a private Telegram bot as a new entry point to Octo (upload images/videos, send social links, search, view in a gallery) and list what Octo needs for it · Status: settings, local Bot API server, `users.tg_id`, `media_files` and the storage layer done; bot code: only the upload demo `../src/telegram/bot.py`, not wired into Octo*

## 1. Where things stand

- **The idea (from the user):** a Telegram bot for **two users** (the user and one other person). It accepts **images and videos**, stores them (MVP: on the Mac's disk, later Google Drive), and gives a way to browse them ("custom widgets", meaning a Telegram Mini App). The bot is **an extra entry point to Octo**, not a separate app: Octo already processes media, social links and RAG search.
- **Host:** the user plans to run it on a spare MacBook set up as an always-on server (no sleep, SSH, Tailscale for remote access).
- **Built so far (2026-12-19):** bot **@octo_save_bot** created; `TELEGRAM_*` settings in `MainSettings` (all optional); the `telegram-bot-api` compose service runs in `--local` mode on `127.0.0.1:8081`, its files bind-mounted to `./telegram_data`, and `getMe` works through it. A 309 MB video sent as a file arrived through it and `getFile` stored it in full under `./telegram_data` (2026-12-19). Every other design point in §3 is a proposal unless marked *confirmed*.
- **Cloud Bot API logged out (2026-12-19):** `logOut` was called on `api.telegram.org`, so updates reach only the local server. Never call `api.telegram.org` with the bot token again: any call logs the bot back in there (allowed again 10 minutes after `logOut`). A token rotated with `/revoke` only goes into `.env` and through `localhost:8081`.

## 2. Key facts about current Octo (read from the repo on 2026-12-18)

| Area | Fact | Where |
|---|---|---|
| Ingestion | `PostService.save` stores post urls as `PENDING` → `PostService.process_pending` claims them as a task → `OmniPipeline.run` on the `BackgroundRunner` (HTTP: `POST /save`, `POST /process/all`) | `src/services/posts.py`, `src/services/omni_pipeline.py` |
| Pipeline | Storage first (2026-12-26): `LinkLoader` scrapes, downloads and stores a post's caption and media (`posts.text`, `media_files`, then `posts.loaded_at`), then `OmniPipeline` embeds from the stored files → Qdrant upsert → finalize. Loaded posts skip loading on retry; tasks cut off by a stop resume at startup | `src/services/omni_pipeline.py`, `src/services/link_loader.py` |
| Embedder | EmbeddingGemma 2 (`GEMMA2_OMNI`, 768-d), text + images + video in one space; queries use `prompt_name="SearchQuery"`; every caller holds `EMBED_LOCK` | `src/embedders/` |
| Video embedding | `num_frames = min(32, ceil(duration_s))`, chosen with `np.linspace` across the **whole** video, so long videos are fully but sparsely covered (5 min → 32 frames, about 1 per 9 s) | `src/embedders/managers/omni_manager.py`, `src/utils/video.py` |
| Search | `GET /search?q=` → Qdrant grouped by `post_id`, always filtered by `user_id` → posts hydrated from Postgres | `src/api/routes/search.py`, `src/db/qdrant/manager.py` |
| Qdrant payload | `{user_id, post_id, platform, modality, media_index, created_at}`; point id `uuid5(post_id:modality:media_index)` | `src/db/qdrant/schemas.py` |
| Postgres | `users(id, email, hashed_password)`; `posts(id, url, platform, status, user_id, text, loaded_at, created_at)`, unique `(user_id, url)`; plus `tasks`, `task_posts`, `scraper_statuses`, `recipe_parses` | `src/db/postgres/models.py` |
| Auth | JWT (`POST /auth/token`, `CurrentUserDep`) for user routes; `X-API-Key` for `/api/recipes` | `src/api/auth/` |
| Platforms | `Platform.THREADS`, `INSTAGRAM`; `YOUTUBE` scraper-only; `TELEGRAM` for bot uploads (2026-12-19), rejected by `/save` | `src/enums.py` |
| Service layer (2026-12-19) | All business logic sits in `src/services/`, independent of FastAPI: `services_lifespan()` yields `OctoServices` (`posts`, `search`, `tasks`, `recipes`, `users`); methods raise `ServiceError`s (`NotFound`, `Conflict`, `InvalidInput`, `Unauthorized`); background work goes through `BackgroundRunner`. `src.main` publishes it as `app.state.services` | `src/services/container.py`, `src/services/AGENTS.md` |
| Background-task pattern | `RecipeParseWorker` is a single task owned by `services_lifespan` (`running()` CM, `wake()`) | `src/services/recipe_jobs.py` |
| Paths | `MODELS_PATH`, `TEMP_DIR_PATH` (+ per-platform subfolders) in `MainSettings`; lasting media in `db_settings.MEDIA_DIR_PATH` | `src/settings.py` |

Telegram platform facts (general knowledge, not re-checked against current Telegram docs this session):
- Through the cloud Bot API (`api.telegram.org`), `getFile` downloads only files **up to 20 MB**. A self-hosted **local Bot API server** (`telegram-bot-api`, needs `api_id`/`api_hash` from my.telegram.org) raises this to 2 GB and can hand back local file paths.
- A photo sent the normal way is recompressed. An original arrives only when sent "as File" (`message.document` with an image/video mime type).
- An album arrives as separate messages that share a `media_group_id`.
- A Mini App (Web App) needs a public **HTTPS** URL and receives signed `initData`, which the server must check with an HMAC derived from the bot token.
- Google Drive: service accounts have no storage quota of their own, so uploads to a personal Drive need **OAuth user credentials** (stored refresh token), or a Shared Drive.

## 3. Decisions

| # | Decision | Status | Reason |
|---|---|---|---|
| D1 | The bot is an entry point to Octo, reusing its pipeline, embedder and search | **confirmed** by user | Octo already does the hard part (multimodal RAG) |
| D2 | Media: images + videos; storage on local disk for the MVP, Google Drive later | **confirmed** by user | — |
| D3 | Run the bot inside the FastAPI lifespan with **long polling**, following the `RecipeParseWorker` pattern; handlers call services directly, not over HTTP | **confirmed** by user | No public URL needed for the bot itself; one process; matches the existing lifespan contract |
| D4 | Telegram uploads become `posts` with `platform=telegram`. Single file: `telegram://<file_unique_id>`; album: `telegram://album/<hash of its file_unique_ids>` (the first file's id alone would drop a new album that starts with a photo sent before) | **confirmed** by user | Unique `(user_id, url)` + `on_conflict_do_nothing` dedupes resends for free |
| D5 | Lasting media storage on obstore (`src/db/storage/`, `LocalStore` now; a remote obstore store or Drive later) plus a `media_files` table. Rows keep `media_index`, but search does not use it: hits are posts, and their files are looked up by `post_id` | **done**; obstore + `media_index` rule **confirmed** by user | Uploads have no url to re-fetch; the gallery needs originals and thumbnails |
| D6 | Also keep media downloaded for social-link posts in the same storage | **done** (2026-12-26) | Lets the gallery show them and honours the "never re-scrape" preference in root `AGENTS.md` |
| D7 | One album (`media_group_id`) = one post, its files numbered by `media_index` in album order | **confirmed** by user | A search hit on any file leads to the whole group through `post_id`; needs a short debounce |
| D12 | Telegram files fail one by one: the others are stored and embedded, the post ends `FAILED` with a reason per missing file, the bot replies to each failed message and offers **Retry**, which fetches only the missing files into the same post. Link posts stay all or nothing | **confirmed** by user | Uploads are the user's own files; public link urls rarely fail |
| D13 | `media_group_id` is kept on the post (indexed column) and survives retries, which reuse the stored `file_id` | **confirmed** by user | Finds the group again; an item arriving after the debounce joins its existing post |
| D14 | Each user can save the same link as their own post | **done** (2026-12-26) | Ownership stays per user (D11) |
| D8 | Use a local Bot API server from the start | **done** (compose `telegram-bot-api`, `--local`) | Phone videos often pass 20 MB |
| D11 | Libraries: **separate + shared view**. Each post keeps the sender's `user_id`; the gallery and search can show both linked users' items by filtering Qdrant on `user_id` with `MatchAny` over the linked users. No `libraries` table | **confirmed** by user | Ownership stays per user, both can browse everything, no schema change to `posts` or the Qdrant payload |
| D9 | Mini App served by Octo's FastAPI, exposed via Tailscale Funnel or Cloudflare Tunnel; no router port-forwarding | proposed | HTTPS without opening the home network |
| D10 | Drive: OAuth user credentials; possibly Drive as a backup copy, with local disk staying the serving store | proposed | Service accounts can't store files in a personal Drive; local serving keeps the gallery fast |

**Open:** how a user picks own vs both in the gallery and bot search (a toggle, or both by default); the set of "linked users" is every user with `tg_id` set.

## 4. What to add to Octo (proposed work list)

**Data (Alembic revision under `alembic/versions/<year>/<month>/`)**
- Done (revision `bc73ed48363e`): `users.tg_id BIGINT UNIQUE NULL` + `users.username` (Telegram @username, display only). The bot's allowlist is "has a linked user": `OctoServices.users.by_tg_id(tg_id)` returns the user or raises `UnauthorizedError`. Link with `make admin args="--email ... --password ... --tg-id ... --username ..."`. The user's own id is `746566675` (@Solyanchikk).
- Done (revision `138be4866095`): `media_files` (`MediaFilePostgres`): `id`, `post_id` FK `ON DELETE CASCADE`, `media_index` (position in the post, images and videos counted together; ordering and display only, search never maps through it), `modality`, `storage` (`StorageBackend`: `local`/`gdrive`), `storage_key` (path relative to `MEDIA_DIR_PATH`, or Drive file id), `mime_type`, `size_bytes`, `width`, `height`, `duration_s`, `thumb_key`, `telegram_file_unique_id` (indexed), `created_at`. Unique `(post_id, media_index)` and `(storage, storage_key)`. Read and written through `MediaService` (`upsert_media_file`, `get_media_files_by_post`, `delete_media_files_by_post`, schema `MediaFile`).
- Done: `Platform.TELEGRAM` (`'telegram'` added to the Postgres `platform` type by the same revision); `/save` keeps rejecting it because `LinkScraper.classify_platform` never returns it.

**Settings (`MainSettings`)**
- Done: `db_settings.MEDIA_DIR_PATH` (`<repo>/media_data`, compose mount `./media_data:/app/media_data`). Keys: `media/<user_id>/<YYYY-MM>/<post_id>_<modality>_<media_index:02d><ext>`, thumbnails at the same path under `thumbs/` as `.jpg` (`src/db/storage/models.py`).
- Done: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_API_URL`, `TELEGRAM_FILES_PATH` (host side of the server's `/var/lib/telegram-bot-api/<token>`; `getFile` returns container paths, so swap that whole prefix: aiogram `SimpleFilesPathWrapper(server_path=Path("/var/lib/telegram-bot-api") / <token>, local_path=TELEGRAM_FILES_PATH)`), `TELEGRAM_API_ID`/`TELEGRAM_API_HASH` (read only by the compose service). To add: `TELEGRAM_MINIAPP_URL`, later `GDRIVE_*`.
- In `--local` mode the server never deletes downloaded files: the bot calls `MediaService.store(..., remove_source=True)`, which deletes the `./telegram_data` copy once the row is committed.

**Code**
- Done (2026-12-19): `src/db/storage/` (`StorageManager` over obstore `LocalStore`), `src/utils/media.py` (probe, 480 px JPEG thumbnails via Pillow/PyAV with EXIF and video display rotation applied, HEIC via `pillow-heif`), `src/services/media.py` `MediaService` (`OctoServices.media`). A 309 MB iPhone `.MOV` stores in under 0.5 s (APFS clone).
- `TelegramLoader` (`src/services/`, next to `LinkLoader`): for posts without `loaded_at`, `getFile` each item not stored yet → `MediaService.store(remove_source=True)`, one `try/except` around both per item (D12), then `mark_post_loaded` when nothing is missing. The `Bot` client is built in `services_lifespan`, because the loader and the polling task share it.
- Migration: `posts.source_data` (JSON: per item `file_id`, `file_unique_id`, `message_id`, modality, mime type; never returned by the API) and `posts.media_group_id` (indexed, null for links and single files).
- `src/telegram/` package (an entry point next to `src/api/`, not a service): aiogram 3 dispatcher entered in `src.main`'s lifespan with the same `OctoServices`; handlers bind a fresh `LOG_ID` per update, call service methods (`posts.save` + `posts.process_pending`, `search.search`, `tasks.*`) and turn `ServiceError`s into replies.

  | Input | Action |
  |---|---|
  | photo / video / image-or-video document | `PENDING` post with `source_data` → `posts.process_pending` → `TelegramLoader` downloads and stores → reply "saved" or per-file errors + Retry |
  | Instagram/Threads link | same path as `/save` + process |
  | plain text | embed + search → reply with `sendMediaGroup` of the top hits + an "Open gallery" Mini App button |
  | `/gallery` | Mini App button |
  | anyone not linked | ignore silently |
- Auth: `TelegramUserDep` that checks Mini App `initData` (HMAC, `auth_date` freshness) and loads the user through `UserService.by_tg_id`, next to `CurrentUserDep`.
- Routes: `GET /media` (paged gallery, filters by sender/date/modality), `GET /media/{id}` (`FileResponse`, so Range requests work for video seeking), `GET /media/{id}/thumb`; search reuses `/search` logic.
- Mini App front end: one static page (thumbnail grid, filters, full view, `<video>` player, search box), served by FastAPI.

**Repo rules to follow (from `AGENTS.md`)**
- New package or folder → its own `AGENTS.md` + Child DOX Index entries; route changes → update `postman/collections/Octo/`; new deps in `pyproject.toml` (`aiogram`, later `google-api-python-client` + `google-auth-oauthlib`); hand-run scripts only in `cli/`; format with `pyfmt src alembic cli`; English + Ukrainian only.

## 5. Gotchas

- `EMBED_LOCK` is shared with `/search`: a large upload batch delays searches. Acceptable for two users.
- `posts.url` is `NOT NULL` and unique per user, so a synthetic `telegram://` url is needed (D4).
- The handler only saves the `PENDING` post; the pipeline downloads. A post is therefore never claimed before its files can be fetched, and retries and restarts work the same as for links.
- One poller per token and one process per database: never run `make up` and the compose `app` together.
- The Mini App URL must be public, but the media routes must still reject anything without valid `initData` (or JWT).
- Media can arrive as `message.document` (sent "as File") with a `video/*` or `image/*` mime type; the 309 MB test video did, and the server stored it under `documents/`, not `videos/`.
- `getFile` returns only after the local server has downloaded the file (18 s for 309 MB): reply first, then download in the background.
- The Bot API server hardcodes the token as its data folder's name. Compose mounts only that folder's contents to `./telegram_data`, so host paths are token-free, but every raw `getFile` path still contains it (`/var/lib/telegram-bot-api/<token>/...`): never log or reply with one, only the mapped host path.
- After a token rotation, empty `./telegram_data` (it holds the old token's session) and recreate the `telegram-bot-api` container: the mount target is built from `TELEGRAM_BOT_TOKEN`.
- Laptop as server: if FileVault is on, nothing starts after a power cut until it is unlocked; plan for that or accept it.

## 6. Next steps

- [x] Decide: separate vs shared library → separate + shared view (D11)
- [x] Decide D3, D4, D7, D12–D14 (2026-12-26)
- [ ] Decide D9, D10 (accept or change)
- [x] Alembic revision: `users.tg_id` + `users.username`; allowlist via `UserService.by_tg_id`
- [x] Alembic revision: `media_files`, `Platform.TELEGRAM` (`138be4866095`)
- [x] Storage layer: `src/db/storage/` (obstore `LocalStore`), thumbnails, `MEDIA_DIR_PATH`, `MediaService` (2026-12-19)
- [ ] `TelegramLoader` + migration (`source_data`, `media_group_id`)
- [x] Link posts keep their downloaded media in storage (D6, 2026-12-26)
- [x] Local Bot API server on the Mac (compose `telegram-bot-api`; `make up` starts it)
- [x] `logOut` from the cloud Bot API (2026-12-19)
- [x] Service layer: business logic moved out of the API routes into `src/services/` (2026-12-19)
- [ ] Bot in the lifespan: upload, link and text-search handlers, allowlist, album debounce
- [ ] `TelegramUserDep` + `/media` routes + Mini App page; expose via Tailscale Funnel or Cloudflare Tunnel
- [ ] Remote copy: Drive (OAuth, own code: obstore has no Drive store) or GCS (obstore `GCSStore`, see `legacy_gcs/`) + background sync
- [ ] DOX pass: new `AGENTS.md` files, root index, Postman

*Sources: repo files read on 2026-12-18 (paths in §2); local-server setup checked on 2026-12-19 (`getMe` over `http://localhost:8081`, container started with `--local`); the user's own description of the bot idea; Telegram/Drive limits are from general knowledge and should be checked against current docs before building. Everything in §3–§4 not marked confirmed is a proposal from the planning chat.*

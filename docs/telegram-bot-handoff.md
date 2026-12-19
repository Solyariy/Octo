# Telegram Bot + Media Storage: Handoff

*Date: 2026-12-18 · Purpose: plan a private Telegram bot as a new entry point to Octo (upload images/videos, send social links, search, view in a gallery) and list what Octo needs for it · Status: design only, no code written yet*

## 1. Where things stand

- **The idea (from the user):** a Telegram bot for **two users** (the user and one other person). It accepts **images and videos**, stores them (MVP: on the Mac's disk, later Google Drive), and gives a way to browse them ("custom widgets", meaning a Telegram Mini App). The bot is **an extra entry point to Octo**, not a separate app: Octo already processes media, social links and RAG search.
- **Host:** the user plans to run it on a spare MacBook set up as an always-on server (no sleep, SSH, Tailscale for remote access).
- **Nothing has been built yet.** Every design point in §3 is a proposal unless marked *confirmed*.

## 2. Key facts about current Octo (read from the repo on 2026-12-18)

| Area | Fact | Where |
|---|---|---|
| Ingestion | `POST /save` stores post urls as `PENDING` → `POST /process/all` claims them as a task → `OmniPipeline.run` in `BackgroundTasks` | `src/api/routes/posts.py`, `src/services/omni_pipeline.py` |
| Pipeline | scrape → download into an `aiofiles` `TemporaryDirectory` under `TEMP_DIR_PATH` → embed → Qdrant upsert → finalize. **The temp dir is deleted after embedding: Octo keeps no media files**, only `posts` rows + vectors | `src/services/omni_pipeline.py` |
| Embedder | EmbeddingGemma 2 (`GEMMA2_OMNI`, 768-d), text + images + video in one space; queries use `prompt_name="SearchQuery"`; every caller holds `EMBED_LOCK` | `src/embedders/` |
| Video embedding | `num_frames = min(32, ceil(duration_s))`, chosen with `np.linspace` across the **whole** video, so long videos are fully but sparsely covered (5 min → 32 frames, about 1 per 9 s) | `src/embedders/managers/omni_manager.py`, `src/utils/video.py` |
| Search | `GET /search?q=` → Qdrant grouped by `post_id`, always filtered by `user_id` → posts hydrated from Postgres | `src/api/routes/search.py`, `src/db/qdrant/manager.py` |
| Qdrant payload | `{user_id, post_id, platform, modality, media_index, created_at}`; point id `uuid5(post_id:modality:media_index)` | `src/db/qdrant/schemas.py` |
| Postgres | `users(id, email, hashed_password)`; `posts(id, url UNIQUE, platform, status, user_id, created_at)`; plus `tasks`, `task_posts`, `scraper_statuses`, `recipe_parses` | `src/db/postgres/models.py` |
| Auth | JWT (`POST /auth/token`, `CurrentUserDep`) for user routes; `X-API-Key` for `/api/recipes` | `src/api/auth/` |
| Platforms | `Platform.THREADS`, `INSTAGRAM`; `YOUTUBE` scraper-only; `# TELEGRAM = "telegram"` is a commented-out todo | `src/enums.py` |
| Background-task pattern | `RecipeParseWorker` is a single task owned by the lifespan (`running()` CM, `wake()`), entered in `src.main`'s `AsyncExitStack` and published on `app.state` | `src/services/recipe_jobs.py`, `src/main.py` |
| Paths | `MODELS_PATH`, `TEMP_DIR_PATH` (+ per-platform subfolders) in `MainSettings`; no lasting media folder exists | `src/settings.py` |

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
| D3 | Run the bot inside the FastAPI lifespan with **long polling**, following the `RecipeParseWorker` pattern; handlers call services directly, not over HTTP | proposed | No public URL needed for the bot itself; one process; matches the existing lifespan contract |
| D4 | Telegram uploads become `posts` with `platform=telegram`, `url = "telegram://<file_unique_id>"` | proposed | The existing `UNIQUE(url)` + `on_conflict_do_nothing` dedupes resends for free |
| D5 | Add lasting media storage behind a `MediaStorage` interface (`LocalStorage` now, `GDriveStorage` later) and a `media_files` table | proposed | Uploads have no url to re-fetch; the gallery needs originals and thumbnails |
| D6 | Also keep media downloaded for social-link posts in the same storage | proposed (open option) | Lets the gallery show them and honours the "never re-scrape" preference in root `AGENTS.md` |
| D7 | One album (`media_group_id`) = one post with several `media_index` items | proposed | Matches Octo's post → media items model; needs a short debounce |
| D8 | Use a local Bot API server from the start | proposed | Phone videos often pass 20 MB |
| D9 | Mini App served by Octo's FastAPI, exposed via Tailscale Funnel or Cloudflare Tunnel; no router port-forwarding | proposed | HTTPS without opening the home network |
| D10 | Drive: OAuth user credentials; possibly Drive as a backup copy, with local disk staying the serving store | proposed | Service accounts can't store files in a personal Drive; local serving keeps the gallery fast |

**Open, blocks the schema:** do the two users get **separate libraries** or **one shared library**? Octo currently scopes every post and search to one `user_id`, so separate libraries work as-is. A shared one needs a `library`/`space` concept on `posts` and in the Qdrant payload (`PAYLOAD_INDEXES`), with search filtering by space instead of `user_id`.

## 4. What to add to Octo (proposed work list)

**Data (Alembic revision under `alembic/versions/<year>/<month>/`)**
- `users.telegram_user_id: BIGINT UNIQUE NULL`. The bot's allowlist is "has a linked user"; link with a CLI (`cli.postgres` extension or a new `cli.telegram_link`).
- `media_files`: `id`, `post_id FK`, `media_index`, `modality`, `storage` (`local`/`gdrive`), `storage_key` (path or Drive file id), `mime_type`, `size_bytes`, `width`, `height`, `duration_s`, `thumb_key`, `telegram_file_unique_id`, `created_at`.
- Uncomment `Platform.TELEGRAM`; decide whether `/save` (`InputPost`) should keep rejecting it (it should: uploads don't come through `/save`).
- If a shared library: a `libraries` table + `posts.library_id` + a Qdrant payload field and index.

**Settings (`MainSettings`)**
- `MEDIA_DIR_PATH` (outside `temp/`; layout `<MEDIA_DIR_PATH>/<user_or_library>/<YYYY-MM>/<post_id>_<media_index>.<ext>`, thumbs alongside).
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_API_URL` (local Bot API server), `TELEGRAM_MINIAPP_URL`. Later `GDRIVE_*`.

**Code**
- `src/storage/`: `MediaStorage` protocol (`save`, `open`/`path`, `delete`, `url_for`), `LocalStorage`; thumbnails via Pillow (images) and PyAV, which is already used, for a video frame.
- `OmniPipeline`: for `platform=telegram`, skip scrape and download and embed from stored files; for social posts, optionally move downloads into storage before the temp dir is cleaned (D6).
- `src/services/telegram_bot.py` (or a `src/telegram/` package): aiogram 3 dispatcher entered in the lifespan `AsyncExitStack`, published on `app.state`.

  | Input | Action |
  |---|---|
  | photo / video / image-or-video document | download → `MediaStorage.save` → post + `media_files` → claim + run `OmniPipeline` → reply "saved" |
  | Instagram/Threads link | same path as `/save` + process |
  | plain text | embed + search → reply with `sendMediaGroup` of the top hits + an "Open gallery" Mini App button |
  | `/gallery` | Mini App button |
  | anyone not linked | ignore silently |
- Auth: `TelegramUserDep` that checks Mini App `initData` (HMAC, `auth_date` freshness) and loads the user, next to `CurrentUserDep`.
- Routes: `GET /media` (paged gallery, filters by sender/date/modality), `GET /media/{id}` (`FileResponse`, so Range requests work for video seeking), `GET /media/{id}/thumb`; search reuses `/search` logic.
- Mini App front end: one static page (thumbnail grid, filters, full view, `<video>` player, search box), served by FastAPI.

**Repo rules to follow (from `AGENTS.md`)**
- New package or folder → its own `AGENTS.md` + Child DOX Index entries; route changes → update `postman/collections/Octo/`; new deps in `pyproject.toml` (`aiogram`, later `google-api-python-client` + `google-auth-oauthlib`); hand-run scripts only in `cli/`; format with `pyfmt src alembic cli`; English + Ukrainian only.

## 5. Gotchas

- `EMBED_LOCK` is shared with `/search`: a large upload batch delays searches. Acceptable for two users.
- `posts.url` is `NOT NULL UNIQUE`, so a synthetic `telegram://` url is needed (D4).
- `OmniPipeline` fails a post on any failed download; for uploads, check the file is stored before creating the post.
- The Mini App URL must be public, but the media routes must still reject anything without valid `initData` (or JWT).
- Laptop as server: if FileVault is on, nothing starts after a power cut until it is unlocked; plan for that or accept it.

## 6. Next steps

- [ ] Decide: separate vs shared library (blocks the migration)
- [ ] Decide D3–D10 (accept or change)
- [ ] Alembic revision: `users.telegram_user_id`, `media_files`, `Platform.TELEGRAM` (+ library tables if shared)
- [ ] `src/storage/` with `LocalStorage` + thumbnails; `MEDIA_DIR_PATH`
- [ ] Telegram branch in `OmniPipeline`
- [ ] Local Bot API server on the Mac (launchd or Docker)
- [ ] Bot in the lifespan: upload, link and text-search handlers, allowlist, album debounce
- [ ] `TelegramUserDep` + `/media` routes + Mini App page; expose via Tailscale Funnel or Cloudflare Tunnel
- [ ] `GDriveStorage` (OAuth) + background sync
- [ ] DOX pass: new `AGENTS.md` files, root index, Postman

*Sources: repo files read on 2026-12-18 (paths in §2); the user's own description of the bot idea; Telegram/Drive limits are from general knowledge and should be checked against current docs before building. Everything in §3–§4 not marked confirmed is a proposal from the planning chat.*

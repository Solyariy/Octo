# src/telegram DOX

## Purpose

- The Telegram entry point, next to `src/api/`: a private bot that saves photos, videos and Instagram/Threads links into Octo and reports how that ended. No business logic lives here

## Ownership

- `bot.py` — `OctoBot(services)`: subscribes `OutcomeReporter` to finished tasks; `running()` CM polls while the app runs. Off without `TELEGRAM_BOT_TOKEN`
- `middleware.py` — `LinkedUserMiddleware`: a fresh `LOG_ID` per update, `user` for handlers through `UserService.by_tg_id`, error replies. Unlinked accounts and group chats get no answer; an unlinked sender's id is logged
- `handlers.py` — `/start`, media, text (links), anything else, the Retry button
- `albums.py` — `AlbumCollector`: an album's messages → one batch, after `ALBUM_WAIT_S` (1.5 s) without a new item
- `messages.py` — `telegram_file` (message → `TelegramFile`), `find_links` (query strings dropped: they differ on every share)
- `reports.py` — `OutcomeReporter`: edits the status message, replies to each failed file of an album, adds Retry
- `texts.py`, `keyboards.py` — every reply, and `RetryPost` callback data

## Local Contracts

- `src.main`'s lifespan order is fixed: build `OctoBot` (subscribes) → `posts.resume_interrupted()` → `bot.running()`. Resumed tasks are then reported, and new ones are never taken for interrupted ones
- Handlers send the status message, make one `services.uploads` call and return. They never download, wait for processing, or touch `db/`; the outcome comes only from `OutcomeReporter`, which also covers retries over HTTP and restarts
- A message is safe once its post is inserted. Before that (at most `ALBUM_WAIT_S` for an album) a killed process loses it; a normal stop waits for running handlers
- The `Bot` client belongs to `services_lifespan` (`src.services.runtime.telegram_client`), always on the local Bot API server. Never call `api.telegram.org`, never log or send a raw `getFile` path (it contains the token)
- One poller per token: never run two instances of the app
- Replies are English, in `texts.py` only, and never show internal errors

## Work Guidance

- A new action is a service method plus a thin handler; register it in `build_router` before `on_other`

## Verification

- `make up`, then from a linked account: a photo, an album with a caption, a link, and the same photo again (`Already saved.`). `media_files` rows and files under `media_data/` must match, and `telegram_data/` must not keep the files

## Child DOX Index

- None

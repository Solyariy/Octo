# src/services/runtime DOX

## Purpose

- Lifespan-owned runtime infrastructure shared inside `src/services/`: background task supervision and the app-scoped Telegram Bot API client

## Ownership

- `background.py` — `BackgroundRunner` (`spawn`, `running()` CM that drains for `BACKGROUND_DRAIN_S` = 30 s, then cancels remaining tasks)
- `telegram_client.py` — `telegram_bot_lifespan()` (the `Bot` on the local Bot API server; `None` without `TELEGRAM_BOT_TOKEN`), `fetch_telegram_file` (`GET_FILE_TIMEOUT_S` = 600 s, retries stale paths after removal), `without_token`

## Local Contracts

- Leaf layer inside `src/services/`: imports only `src.settings`, `src.utils`, and third-party packages — never `use_cases/`, `pipelines/`, `errors.py`, `schemas.py`, `src.api` or `src.telegram`
- Background work goes through `BackgroundRunner.spawn`, never FastAPI `BackgroundTasks` or a bare `create_task`: the runner holds strong references and drains at shutdown. `create_task` copies contextvars, so spawned work keeps the caller's `LOG_ID`. A pipeline cut off at the drain deadline leaves its posts `IN_PROCESS` for `PostService.resume_interrupted`
- The `Bot` client always points at the local Bot API server (`TELEGRAM_API_URL`, `--local` mode) with `SimpleFilesPathWrapper` mapping `/var/lib/telegram-bot-api/<token>` to `TELEGRAM_FILES_PATH`. Never call `api.telegram.org`, and always strip tokens via `without_token` before logging or storing errors from Telegram file paths

## Work Guidance

## Verification

- Covered by `make up` shutdown drain and Telegram upload verification in `../AGENTS.md` and `../../telegram/AGENTS.md`

## Child DOX Index

- None

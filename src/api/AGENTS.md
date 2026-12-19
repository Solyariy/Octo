# src/api DOX

## Purpose

- The HTTP surface of Octo: route modules, request/response models, auth mechanisms, and the FastAPI dependencies routes resolve against

## Ownership

- `router.py` — `main_router`, the one router `src.main` mounts; it only includes the `routes/` modules and declares no routes
- `routes/` — every endpoint, one module per area (health, auth, posts, search, tasks, recipes); see `routes/AGENTS.md`
- `requests.py` — request bodies clients send: `InputPost` (`url` validated by `LinkScraper.classify_platform`, computed `platform`; also imported by `src.db.postgres.manager` and `cli.seeder`, so this module never imports `routes/`) and `RecipeParseRequest` (Instagram-only `url`, `callback_url`, `config`, `force_av`, `force`, `external_id`, computed `shortcode`)
- `responses.py` — API-only response shapes: `PipelineConfigInfo` (one `pipeline-configs.yaml` entry), `SearchHit` (post + score + matched `modality`/`media_index`), `SearchPage` (a fastapi-pagination `Page` without `total`) and `TaskPage` (with `total`)
- `dependencies.py` — `app.state` accessors and the `Annotated` aliases routes use: app-scoped `AiohttpClientDep`, `EmbedderDep`, `RecipeWorkerDep`; per-request `QdrantManagerDep`, `PostgresManagerDep`; and `OmniPipelineDep`, an `OmniPipeline` built from those for `POST /process/all` and task retries
- `middleware.py` — `trace_requests`, the HTTP middleware that logs each request's span and returns its `log_id` as the `X-Request-ID` response header. It never sets `LOG_ID` itself: its first log line triggers `get_log_id()`, which binds a fresh UUID. Incoming `X-Request-ID` headers are ignored
- `auth/` — auth mechanisms, no routes: `auth_manager.py` (`AuthManager`: JWT issue/verify, password hashing, `authenticate_tg_user` (Telegram id → linked `UserInfo`, 401 when none; callers pass only a Telegram-vouched id: a bot update or HMAC-checked Mini App `initData`); `cli.postgres` uses it for `make admin`), `dependencies.py` (`oauth2_scheme` → `/auth/token`, `get_current_user`, `CurrentUserDep`), `api_key.py` (`require_api_key` / `ApiKeyDep`: `X-API-Key` vs `RECIPE_API_KEY`, `secrets.compare_digest`; 401 on mismatch, 503 when the setting is unset), `schemas.py` (`Token`, `TokenData`)

## Local Contracts

- `src.main` includes only `main_router`; a new route module is included in `router.py`, and routes are never declared in `router.py` or `main.py`
- Long-lived clients are created once in the `lifespan` of `src.main`, stored on `app.state`, and reached only through the `Depends` accessors here — never by importing a client module inside a route
- Routes declare dependencies through the `*Dep` aliases and never construct a manager or pipeline themselves. Managers are cheap, stateless wrappers around a connection; one per request is intentional, and FastAPI's per-request dependency cache makes a route's `PostgresManagerDep` the same instance as the one inside its `OmniPipelineDep`
- Keep the accessors `async def`: a sync `def` dependency costs a threadpool hop for what is a bare attribute read
- Response models come from `src.db.postgres.schemas` (incl. `RecipeParseJob`, whose `result` is never serialized), `src.services.schemas` (`ProcessingAccepted`, `RecipeParseAccepted`), `src.utils.annotations` or `responses.py`; `requests.py` holds only what clients send
- `get_current_user` converts any lookup failure into `401`; it never leaks the underlying exception
- Auth split: user routes take `CurrentUserDep` (JWT); `/api/recipes` is service-to-service and takes only the API key, so its jobs carry no `user_id`; `GET /health` and `POST /auth/token` take neither
- Query filters are fastapi-filter models from `src.db.qdrant.filters`, injected with `FilterDepends`; they never carry `user_id`, which routes add server-side. Unknown query params are ignored by FastAPI, not rejected
- Pagination uses fastapi-pagination `Params` (`page`, `size` ≤ 100) and `<Page>.create(items, params=params)`. Do not call `add_pagination`: fastapi-pagination 0.15.16 crashes against FastAPI 0.139 (`get_body_field` signature)
- Every request is traced: read the id only through `get_log_id()`, never set or reset `LOG_ID` inside a route, or the request's logs split across ids

## Work Guidance

## Verification

- `docker compose up --build`, then `GET localhost:8000/health` must return `{"ok": true}`
- No automated checks; manual end-to-end flow in `src/services/AGENTS.md`

## Child DOX Index

- `routes/AGENTS.md` — one module per endpoint area: each route's behaviour, status codes and errors, and the Postman sync rule

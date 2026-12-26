# src/api DOX

## Purpose

- The HTTP surface of Octo, one adapter over `src.services`: route modules, HTTP-only request/response models, auth mechanisms, error mapping, and the FastAPI dependencies routes resolve against. No business logic lives here

## Ownership

- `router.py` — `main_router`, the one router `src.main` mounts; it only includes the `routes/` modules and declares no routes
- `routes/` — every endpoint, one module per area (health, auth, posts, search, tasks, recipes); see `routes/AGENTS.md`
- `requests.py` — HTTP-only request bodies: `RecipeParseRequest` (Instagram-only `url`, `callback_url`, `config`, `force_av`, `force`, `external_id`, computed `shortcode`; the `docs/recipe-api.md` contract). Domain inputs such as `InputPost` live in `src.services.schemas`
- `responses.py` — pagination wrappers: `SearchPage` (fastapi-pagination `Page[SearchHit]` without `total`) and `TaskPage` (with `total`)
- `dependencies.py` — `ServicesDep` (the `OctoServices` on `app.state.services`) and the aliases routes use: `PostServiceDep`, `SearchServiceDep`, `TaskServiceDep`, `RecipeServiceDep`; `PostgresManagerDep` only for JWT auth
- `errors.py` — `register_error_handlers(app)` (called by `src.main`): `ServiceError` → `{"detail": message}` with `NotFoundError` 404, `ConflictError` 409, `InvalidInputError` 422, `UnauthorizedError` 401
- `middleware.py` — `trace_requests`, the HTTP middleware that logs each request's span and returns its `log_id` as the `X-Request-ID` response header. It never sets `LOG_ID` itself: its first log line triggers `get_log_id()`, which binds a fresh UUID. Incoming `X-Request-ID` headers are ignored
- `auth/` — auth mechanisms, no routes: `auth_manager.py` (`AuthManager`: JWT issue/verify, password hashing; `cli.postgres` uses it for `make admin`; Telegram-id lookup is `src.services.use_cases.users.UserService.by_tg_id`), `dependencies.py` (`oauth2_scheme` → `/auth/token`, `get_current_user`, `CurrentUserDep`), `api_key.py` (`require_api_key` / `ApiKeyDep`: `X-API-Key` vs `RECIPE_API_KEY`, `secrets.compare_digest`; 401 on mismatch, 503 when the setting is unset), `schemas.py` (`Token`, `TokenData`)

## Local Contracts

- `src.main` includes only `main_router`; a new route module is included in `router.py`, and routes are never declared in `router.py` or `main.py`
- `src.main`'s lifespan enters `src.services.lifespan.services_lifespan` and stores its `OctoServices` as the only `app.state` entry, `services` (it also runs the Telegram bot, `src/telegram/`); routes reach it only through the `*Dep` aliases here
- Routes are adapters: map params to one service call, wrap the result (pagination, status code) and return it. They never build a client, manager, pipeline or service, never use `BackgroundTasks`, and never raise `HTTPException` for a domain failure: services raise `ServiceError` and `errors.py` maps it. `HTTPException` stays only in `auth/`
- Keep the accessors `async def`: a sync `def` dependency costs a threadpool hop for what is a bare attribute read
- Response models come from `src.db.postgres.schemas` (incl. `RecipeParseJob`, whose `result` is never serialized), `src.services.schemas` (`ProcessingAccepted`, `RecipeParseAccepted`, `PipelineConfigInfo`, `SearchHit`), `src.utils.annotations` or `responses.py`; `requests.py` holds only HTTP-only bodies
- `get_current_user` converts any lookup failure into `401`; it never leaks the underlying exception
- Auth split: user routes take `CurrentUserDep` (JWT); `/api/recipes` is service-to-service and takes only the API key, so its jobs carry no `user_id`; `GET /health` and `POST /auth/token` take neither
- Query filters are fastapi-filter models from `src.db.qdrant.filters`, injected with `FilterDepends`; they never carry `user_id`, which routes add server-side. Unknown query params are ignored by FastAPI, not rejected
- Pagination uses fastapi-pagination `Params` (`page`, `size` ≤ 100) and `<Page>.create(items, params=params)`. Do not call `add_pagination`: fastapi-pagination 0.15.16 crashes against FastAPI 0.139 (`get_body_field` signature)
- Every request is traced: read the id only through `get_log_id()`, never set or reset `LOG_ID` inside a route, or the request's logs split across ids

## Work Guidance

## Verification

- `docker compose up --build`, then `GET localhost:8000/health` must return `{"ok": true}`
- `uv run python -c "from src.main import app; app.openapi()"` must import cleanly; operationIds must not change
- No automated checks; manual end-to-end flow in `src/services/AGENTS.md`

## Child DOX Index

- `routes/AGENTS.md` — one module per endpoint area: each route's behaviour, status codes and errors, and the Postman sync rule

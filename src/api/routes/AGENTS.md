# src/api/routes DOX

## Purpose

- Every HTTP endpoint of Octo, one module per area; `src/api/router.py` includes each module's router into `main_router`

## Ownership

- `health.py` — `health_router`: `GET /health` (no auth)
- `auth.py` — `auth_router` (prefix `/auth`): `POST /auth/token` (OAuth2 password form → `Token`, no auth), `GET /auth/users/me/` (JWT)
- `posts.py` — `posts_router`, in lifecycle order: `POST /save`, `POST /process/all`, `GET /posts/{post_id}` (JWT)
- `search.py` — `search_router`: `GET /search` (JWT); the depth cap `SEARCH_MAX_DEPTH` lives in `src.services.use_cases.search`
- `tasks.py` — `tasks_router` (prefix `/api/tasks`): `GET /api/tasks`, `GET /api/tasks/{task_id}`, `POST /api/tasks/{task_id}/retry` (JWT)
- `recipes.py` — `recipes_router` (prefix `/api/recipes`, router-level `ApiKeyDep`): `GET /configs`, `POST /parse`, `GET /parse/{job_id}`; caller contract in `docs/recipe-api.md`

## Local Contracts

- One module per area; each exposes one `<area>_router = APIRouter(...)` carrying its own `prefix` and lowercase `tags=["<area>"]` (its Swagger group), and is included in `src/api/router.py`
- Route function names feed the OpenAPI `operationId` (`<function>_<path>_<method>`); renaming one changes the published contract
- Routes hold no logic: each calls one method of its area's service (`PostService`, `SearchService`, `TaskService`, `RecipeService`) and only wraps the result; the behaviour below is implemented there, and the routes own only status codes, pagination and auth
- A missing row and another user's row answer the same `404`, so ids leak nothing
- Adding, removing or changing a route or its params also updates the matching request in `postman/collections/Octo/` (see `postman/AGENTS.md`)

## Work Guidance

- `POST /save` takes a non-empty list of `InputPost`. Any url no scraper supports fails the whole request with `422`. Rows are inserted as `PENDING` with `on_conflict_do_nothing` on the unique `(user_id, url)`, so urls this user already saved are skipped and absent from the returned ids
- `POST /process/all` atomically claims the user's `PENDING` posts as `IN_PROCESS` and records the batch as a `tasks` row tagged with its `log_id`. It returns `202 ProcessingAccepted(log_id, task_id, post_ids)` and runs `OmniPipeline.run` on the `BackgroundRunner`, or returns `200` with `task_id: null` and empty `post_ids` when nothing is pending. Progress is visible through logs (`log_id`), `GET /api/tasks/{task_id}` and `GET /posts/{post_id}`
- `GET /posts/{post_id}` returns the caller's `Post` (with `text` and `loaded_at` once its media is stored, and `media_group_id` for a Telegram album), else `404 Post not found`
- `GET /search?q=` (`SearchService.search`) embeds `q` with the shared embedder (`prompt_name="SearchQuery"`, under `EMBED_LOCK`, in a thread), ranks the caller's posts in Qdrant by best-matching point with `PointFilter` applied there, then hydrates them from Postgres (rows gone from Postgres are dropped). `page * size` above `SEARCH_MAX_DEPTH` (1000) answers 422, because grouped queries re-rank every earlier page
- `GET /api/tasks` pages the caller's tasks newest first (`Params`, `TaskPage` with `total`). `GET /api/tasks/{task_id}` returns `TaskDetail`: every post with its `status`, failed `stage` and `error` in that task, else `404 Task not found`
- `POST /api/tasks/{task_id}/retry` answers `409` unless the task's status is `failed`, then re-claims its posts still `FAILED` as a new task and returns `202 ProcessingAccepted` with the new `task_id`; `409 No failed posts left to retry` when none remain
- `POST /api/recipes/parse` resolves `config` (name or keyword) with `find_pipeline_config` (unknown → 422), inserts a `PENDING` `recipe_parses` row with the resolved name and the request's `log_id`, calls `worker.wake()` and returns `202 RecipeParseAccepted`. `GET /api/recipes/parse/{job_id}` → `RecipeParseJob` or `404 Recipe job not found`. `GET /api/recipes/configs` lists `pipeline-configs.yaml`

## Verification

- With the API up: `postman collection run postman/collections/Octo -e "postman/environments/Octo Local.environment.yaml"` exercises every route (side effects and flags in `postman/AGENTS.md`)

## Child DOX Index

- None

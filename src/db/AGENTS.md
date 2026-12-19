# src/db DOX

## Purpose

- Client factories and query managers for every datastore Octo talks to

## Ownership

- Owns the shape every datastore package follows and the rules shared by all of them; delegates datastore detail to `postgres/`, `qdrant/` and `storage/`
- `config.py` — empty placeholder

## Local Contracts

- One package per datastore, each shaped as `init_db` / `models` / `schemas` / `manager`
- Connection settings come from `src.settings.db_settings`; this package defines none of its own. Every one has a default, so `.env` may omit them all
- Defaults target a local stack (`localhost:5555` / `localhost:6333` / `<repo>/media_data`); `docker-compose.yml` overrides the app container to the `postgres` and `qdrant` service hostnames
- No module here builds a connected client at import time. Each datastore exposes an app-scoped `@asynccontextmanager` entered once by `src.services.container.services_lifespan`'s `AsyncExitStack`; any new datastore must follow that shape
- Managers take an already-built connection object in their constructor and never reach for a global

## Work Guidance

- Entry points never touch this package directly: they call `src.services` use cases, which hold the one `PostgresManager` / `QdrantManager` built by `services_lifespan` (managers are stateless wrappers, so one each is shared). Only JWT auth reads `PostgresManagerDep` from `src.api.dependencies`. `StorageManager` is the same: one, over the store `services_lifespan` enters

## Verification

- No automated checks; `docker compose up postgres qdrant` is the only way to exercise these clients

## Child DOX Index

- `postgres/AGENTS.md` — async engine lifecycle, ORM models, `PostgresManager`, pool and session rules
- `qdrant/AGENTS.md` — `AsyncQdrantClient` lifecycle, collection registry and safe initialisation, `QdrantManager`
- `storage/AGENTS.md` — obstore media store (`LocalStore` at `MEDIA_DIR_PATH`), object key layout, `StorageManager`

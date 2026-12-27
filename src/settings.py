from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from pydantic import BeforeValidator, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

LOG_ID = ContextVar("LOG_ID")


class MainSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ROOT_PATH: Path = Path(__file__).parent.parent.resolve()
    MODELS_PATH: Path = ROOT_PATH / "models"
    TEMP_DIR_PATH: Path = ROOT_PATH / "temp"
    INSTAGRAM_TEMP_DIR_PATH: Path = TEMP_DIR_PATH / "instagram"
    THREADS_TEMP_DIR_PATH: Path = TEMP_DIR_PATH / "threads"
    YOUTUBE_TEMP_DIR_PATH: Path = TEMP_DIR_PATH / "youtube"
    RECIPES_TEMP_DIR_PATH: Path = TEMP_DIR_PATH / "recipes"
    LOGS_PATH: Path = ROOT_PATH / "logs"
    LOG_CONSOLE_LEVEL: str = "DEBUG"
    # llama-swap on the GPU PC: serves every recipe-parser model (ASR, OCR, SLM) over the LAN
    LLAMA_SWAP_URL: str
    # Recipe API (`/api/recipes`): `X-API-Key` for callers; unset disables the routes (503).
    RECIPE_API_KEY: SecretStr | None = None
    # HMAC-SHA256 key for the `X-Octo-Signature` webhook header; unset sends unsigned webhooks.
    RECIPE_WEBHOOK_SECRET: SecretStr | None = None
    RECIPE_WEBHOOK_TIMEOUT_S: int = 10
    RECIPE_WEBHOOK_ATTEMPTS: int = 5
    # Idle worker re-checks Postgres this often; new jobs wake it immediately.
    RECIPE_WORKER_POLL_S: int = 30

    HF_AUTH_TOKEN: SecretStr

    SECRET_KEY: SecretStr
    ALGORITHM: str
    ACCESS_TOKEN_EXPIRE_MINUTES: Annotated[
        timedelta,
        BeforeValidator(lambda v: timedelta(minutes=int(v)) if str(v).isdigit() else v),
    ]

    # Telegram bot (@BotFather token); unset keeps the bot off.
    TELEGRAM_BOT_TOKEN: SecretStr | None = None
    # Local Bot API server (compose `telegram-bot-api`, `--local` mode: no 20 MB download cap).
    TELEGRAM_API_URL: str = "http://localhost:8081"
    # Host side of the server's `/var/lib/telegram-bot-api/<token>` bind mount: `getFile` returns
    # paths under that container dir, read from here instead (the token is not in the host path).
    TELEGRAM_FILES_PATH: Path = ROOT_PATH / "telegram_data"
    # my.telegram.org app credentials; only the local Bot API server uses them (compose reads `.env`).
    TELEGRAM_API_ID: int | None = None
    TELEGRAM_API_HASH: SecretStr | None = None


main_settings = MainSettings()


class DBSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    QDRANT_PREFER_GRPC: bool = False
    QDRANT_API_KEY: SecretStr | None = None
    QDRANT_TIMEOUT: int = 30
    # None leaves the client default (3 for the gRPC channel pool).
    QDRANT_POOL_SIZE: int | None = None
    QDRANT_CHECK_COMPATIBILITY: bool = True
    QDRANT_HTTP_PORT: str
    QDRANT_GRPC_PORT: str

    @property
    def QDRANT_URL(self):
        return f"http://localhost:{self.QDRANT_HTTP_PORT}"

    POSTGRES_PORT: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str

    @property
    def POSTGRES_URL(self):
        return (
            f"postgresql+asyncpg://"
            f"{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@"
            f"localhost:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    POSTGRES_ECHO: bool = False
    # Pools are per worker process: with `gunicorn -w N` the ceiling against
    # Postgres is N * (POSTGRES_POOL_SIZE + POSTGRES_MAX_OVERFLOW).
    POSTGRES_POOL_SIZE: int = 10
    POSTGRES_MAX_OVERFLOW: int = 0
    POSTGRES_POOL_TIMEOUT: int = 30
    POSTGRES_POOL_RECYCLE: int = 1800
    # compose restarts Postgres out from under pooled connections.
    POSTGRES_POOL_PRE_PING: bool = True

    # Lasting media store (obstore `LocalStore` root, `src/db/storage`); never under `temp/`.
    MEDIA_DIR_PATH: Path = main_settings.ROOT_PATH / "media_data"


db_settings = DBSettings()

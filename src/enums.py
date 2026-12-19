from enum import StrEnum


class Platform(StrEnum):
    # supported
    THREADS = "threads"
    INSTAGRAM = "instagram"

    # scraper only: named by `ScraperStatusError`, not accepted by `/save`
    YOUTUBE = "youtube"

    # Telegram bot uploads (`telegram://<file_unique_id>` urls); never classified from a link,
    # so `/save` rejects it
    TELEGRAM = "telegram"

    # todo
    # TIKTOK = "tiktok"


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    IN_PROCESS = "in_process"
    SUCCESS = "success"
    FAILED = "failed"


class Modality(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"


class WebhookStatus(StrEnum):
    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"


class StorageBackend(StrEnum):
    """Where a `media_files` row's bytes live (`storage_key` is a path or a Drive file id)."""

    LOCAL = "local"
    GDRIVE = "gdrive"

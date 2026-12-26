"""Everything the bot says, and how a post's outcome reads."""

from src.db.postgres.schemas import TaskPost, TelegramFile
from src.enums import ProcessingStatus
from src.services.schemas import PipelineStage, UploadState

HELP = (
    "Send me photos, videos, or Instagram and Threads links, and I'll save them.\n"
    "To keep the original quality, send photos and videos as files."
)
UNSUPPORTED = "I can only save photos, videos, and Instagram or Threads links."
UNSUPPORTED_FILE = "I can't save this one: it isn't a photo or a video."
UNSUPPORTED_LINK = "I can't save this link: only Instagram and Threads posts are supported."
UNEXPECTED_ERROR = "Something went wrong. Please try again."
RETRYING = "Trying again…"
RETRY_BUTTON = "Retry"
ALREADY_RETRIED = "This was already retried."

STATES = {
    UploadState.ALREADY_SAVED: "Already saved.",
    UploadState.IN_PROCESS: "Already being saved.",
    UploadState.FAILED_BEFORE: "You sent this before, but it wasn't fully saved.",
}

_INDEXING_FAILED = "Saved, but I couldn't make it searchable."
_STAGES = {
    PipelineStage.SCRAPE: "I couldn't open this post. It may be private or deleted.",
    PipelineStage.DOWNLOAD: "I couldn't download the files.",
    PipelineStage.SAVE: "I couldn't write the files to disk.",
    PipelineStage.EMBED: _INDEXING_FAILED,
    PipelineStage.STORE: _INDEXING_FAILED,
    PipelineStage.FINALIZE: "Saving was interrupted too many times.",
}


def saving(files: int) -> str:
    return f"Saving {files} files…" if files > 1 else "Saving…"


def outcome(item: TaskPost) -> str:
    """One finished post, for its status message."""
    files = item.post.source_data.files
    failed = sum(file.error is not None for file in files)
    if item.status == ProcessingStatus.SUCCESS:
        return f"Saved {len(files)} files." if len(files) > 1 else "Saved."
    if failed and len(files) > 1:
        return f"Saved {len(files) - failed} of {len(files)} files."
    if failed:
        return file_error(files[0])
    if item.stage == PipelineStage.SCRAPE and "ScraperStatusError" in (item.error or ""):
        name = item.post.platform.value.capitalize()
        return f"{name} is refusing requests right now. Try again later."
    return _STAGES.get(item.stage, UNEXPECTED_ERROR)


def file_error(file: TelegramFile) -> str:
    if is_unreadable(file):
        return "I couldn't open this file. It may be damaged or in a format I don't know."
    if "Timeout" in file.error:
        return "Telegram took too long to deliver this file."
    return "I couldn't download this file."


def is_unreadable(file: TelegramFile) -> bool:
    """The file itself is the problem, so a retry cannot help."""
    return file.error is not None and file.error.startswith("UnreadableFileError")

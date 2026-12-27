"""Project logging: structlog over stdlib `logging`, one console handler and JSONL files.

Console: `ConsoleRenderer` on stdout, level `LOG_CONSOLE_LEVEL` (settings / env).
Files, under `main_settings.LOGS_PATH` (`runs/logs/`), always DEBUG:
    <YYYY-MM-DD>/<HH-MM-SS>_<entry>_<pid>.jsonl   every record of one process (local time)
    errors.jsonl                                  ERROR+ of every process, with `log_file`
    latest.jsonl                                  symlink to the newest process file
Files are created on the first record, so a process that logs nothing leaves no trace.
Third-party stdlib loggers reach both sinks from WARNING up.
"""

import functools
import json
import logging
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

import structlog
from pydantic import BaseModel

from src.settings import main_settings
from src.utils.order import get_log_id

LOGGER_NAME = "main_logger"
ERRORS_FILE = "errors.jsonl"
LATEST_LINK = "latest.jsonl"


def _entry_name() -> str:
    """Name of the running entry point: script stem, `-m` module stem, or `python`."""
    stem = Path(sys.argv[0]).stem if sys.argv and sys.argv[0] not in ("", "-c", "-") else ""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in stem) or "python"


_started = datetime.now()
RUN_LOG_PATH: Path = (
    main_settings.LOGS_PATH
    / _started.strftime("%Y-%m-%d")
    / f"{_started.strftime('%H-%M-%S')}_{_entry_name()}_{os.getpid()}.jsonl"
)


class _LazyFileHandler(logging.FileHandler):
    """Append handler that creates parent folders on first emit; optionally points a symlink at its file."""

    def __init__(self, path: Path, level: int, link: Path | None = None):
        self._link = link
        super().__init__(path, encoding="utf-8", delay=True)
        self.setLevel(level)

    def _open(self):
        path = Path(self.baseFilename)
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = super()._open()
        if self._link is not None:
            tmp = self._link.with_name(f".{self._link.name}.{os.getpid()}")
            tmp.unlink(missing_ok=True)
            tmp.symlink_to(path.relative_to(self._link.parent))
            tmp.replace(self._link)
        return stream


def _json_default(obj):
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, BaseException):
        return f"{type(obj).__name__}: {obj}"
    if isinstance(obj, (set, frozenset, tuple)):
        return list(obj)
    return str(obj)


_HEAD_KEYS = ("timestamp", "level", "logger", "event", "msg", "log_id")


def _order_keys(_, __, event_dict: dict) -> dict:
    """Fixed leading keys so JSONL lines read alike; `traceback` last."""
    head = {k: event_dict.pop(k) for k in _HEAD_KEYS if k in event_dict}
    tail = {k: event_dict.pop(k) for k in ("exception", "traceback") if k in event_dict}
    return {**head, **event_dict, **tail}


def _add_log_file(_, __, event_dict: dict) -> dict:
    event_dict["log_file"] = str(RUN_LOG_PATH.relative_to(main_settings.LOGS_PATH))
    return event_dict


def _configure() -> None:
    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.stdlib.add_logger_name,
    ]
    console_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.TimeStamper(fmt="%H:%M:%S", utc=False),
            structlog.dev.ConsoleRenderer(sort_keys=False),
        ],
    )
    file_processors = [
        structlog.stdlib.ProcessorFormatter.remove_processors_meta,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
    ]
    json_renderer = structlog.processors.JSONRenderer(default=_json_default, ensure_ascii=False)
    run_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[*file_processors, _order_keys, json_renderer],
    )
    errors_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[*file_processors, _add_log_file, _order_keys, json_renderer],
    )

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(main_settings.LOG_CONSOLE_LEVEL.upper())
    console.setFormatter(console_formatter)
    run_file = _LazyFileHandler(
        RUN_LOG_PATH, logging.DEBUG, link=main_settings.LOGS_PATH / LATEST_LINK
    )
    run_file.setFormatter(run_formatter)
    errors_file = _LazyFileHandler(main_settings.LOGS_PATH / ERRORS_FILE, logging.ERROR)
    errors_file.setFormatter(errors_formatter)

    root = logging.getLogger()
    root.handlers = [console, run_file, errors_file]
    root.setLevel(logging.WARNING)
    logging.getLogger(LOGGER_NAME).setLevel(logging.DEBUG)

    structlog.configure(
        processors=[
            *shared,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.DEBUG),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


_configure()
main_logger = structlog.get_logger(LOGGER_NAME)

logging.getLogger("uvicorn").setLevel(logging.WARNING)
logging.getLogger("uvicorn.error").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def _format_traceback(error: BaseException | None) -> str:
    """Full traceback (with causes) of `error`, else of the exception being handled."""
    if error is not None:
        return "".join(traceback.format_exception(error))
    return traceback.format_exc()


def _relative_location(path: str) -> str:
    try:
        return str(Path(path).resolve().relative_to(main_settings.ROOT_PATH))
    except ValueError:
        return path


def inject_traceback(func):

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        f = sys._getframe(kwargs.get("increase_depth", 1))
        func(
            *args,
            **kwargs,
            msg_location=(_relative_location(f.f_code.co_filename), f.f_lineno),
        )

    return wrapper


class Logger:
    """
    basic wrapper around project logger
    use it for convenience
    """

    @staticmethod
    def _get_caller_name(increase_depth: int = 0) -> str:
        """Gets the name of the method that called the logger."""
        return f"[{sys._getframe(2 + increase_depth).f_code.co_name}]"

    @staticmethod
    @inject_traceback
    def info(
            msg: str,
            *,
            msg_location: tuple[str, int] | None = None,
            increase_depth: int = 1,
            event: str = "",
            **kwargs,
    ):
        main_logger.info(
            event + Logger._get_caller_name(increase_depth) + str(msg_location),
            log_id=get_log_id(),
            msg=msg,
            **kwargs,
        )

    @staticmethod
    @inject_traceback
    def debug(
            msg: str,
            *,
            msg_location: tuple[str, int] | None = None,
            increase_depth: int = 1,
            event: str = "",
            **kwargs,
    ):
        main_logger.debug(
            event + Logger._get_caller_name(increase_depth) + str(msg_location),
            log_id=get_log_id(),
            msg=msg,
            **kwargs,
        )

    @staticmethod
    @inject_traceback
    def warning(
            msg: str,
            *,
            error: BaseException | None = None,
            msg_location: tuple[str, int] | None = None,
            increase_depth: int = 1,
            event: str = "",
            **kwargs,
    ):
        main_logger.warning(
            event + Logger._get_caller_name(increase_depth) + str(msg_location),
            log_id=get_log_id(),
            msg=msg,
            **kwargs,
            error=error,
        )

    @staticmethod
    @inject_traceback
    def error(
            msg: str,
            *,
            error: BaseException | None = None,
            msg_location: tuple[str, int] | None = None,
            increase_depth: int = 1,
            event: str = "",
            **kwargs,
    ):
        main_logger.error(
            event + Logger._get_caller_name(increase_depth) + str(msg_location),
            log_id=get_log_id(),
            msg=msg,
            error=error,
            **kwargs,
            traceback=_format_traceback(error),
        )


class LoggerMixin:
    @property
    def _log_prefix(self) -> str:
        class_name = self.__class__.__name__
        return f"[{class_name}]"

    def log_debug(self, msg: str, **kwargs):
        Logger.debug(
            event=self._log_prefix,
            msg=msg,
            increase_depth=2,
            **kwargs,
        )

    def log_info(self, msg: str, **kwargs):
        Logger.info(
            event=self._log_prefix,
            msg=msg,
            increase_depth=2,
            **kwargs,
        )

    def log_warning(self, msg: str, **kwargs):
        Logger.warning(
            event=self._log_prefix,
            msg=msg,
            increase_depth=2,
            **kwargs,
        )

    def log_error(self, msg: str, *, error: BaseException | None, **kwargs):
        Logger.error(
            event=self._log_prefix,
            msg=msg,
            error=error,
            increase_depth=2,
            **kwargs,
        )


def _log_uncaught(exc_type, exc_value, exc_tb) -> None:
    if not issubclass(exc_type, KeyboardInterrupt):
        main_logger.critical(
            "[uncaught]",
            log_id=get_log_id(),
            msg="uncaught exception",
            error=exc_value,
            traceback="".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )
    _previous_excepthook(exc_type, exc_value, exc_tb)


def _log_uncaught_thread(args: threading.ExceptHookArgs) -> None:
    if args.exc_type is not SystemExit:
        main_logger.critical(
            "[uncaught]",
            log_id=get_log_id(),
            msg=f"uncaught exception in thread {args.thread.name if args.thread else '?'}",
            error=args.exc_value,
            traceback="".join(
                traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
            ),
        )
    _previous_thread_excepthook(args)


_previous_excepthook = sys.excepthook
_previous_thread_excepthook = threading.excepthook
sys.excepthook = _log_uncaught
threading.excepthook = _log_uncaught_thread

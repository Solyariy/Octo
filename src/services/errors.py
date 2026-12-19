"""Domain errors the services raise; every entry point maps them to its own answer.

The API turns them into HTTP status codes (`src.api.errors`); the Telegram bot will turn them
into reply text. `str(error)` is the user-facing message, so keep it free of internals.
"""


class ServiceError(Exception):
    """Base of every expected failure of a use case."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(ServiceError):
    """The resource is missing or belongs to someone else (both look the same)."""


class ConflictError(ServiceError):
    """The resource exists but its state does not allow the action."""


class InvalidInputError(ServiceError):
    """The input passed validation but cannot be served (unknown config, too deep a page)."""


class UnauthorizedError(ServiceError):
    """The caller is not a known user."""

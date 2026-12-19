"""`UserService`: user lookups that entry points other than the JWT API need."""

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import UserInfo
from src.services.errors import UnauthorizedError


class UserService:
    def __init__(self, pg_manager: PostgresManager):
        self._pg = pg_manager

    async def by_tg_id(self, tg_id: int) -> UserInfo:
        """The Octo user linked to Telegram account `tg_id`; `UnauthorizedError` when none is.

        The caller must take `tg_id` from a source Telegram vouches for (a bot update or
        HMAC-checked Mini App `initData`), never from client input.
        """
        user = await self._pg.get_user_by_tg_id(tg_id=tg_id)
        if user is None:
            raise UnauthorizedError("Telegram account is not linked to a user")
        return user

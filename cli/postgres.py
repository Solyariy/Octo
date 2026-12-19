import argparse
import asyncio

from src.api.auth.auth_manager import AuthManager
from src.db.postgres.init_db import postgres_lifespan
from src.db.postgres.manager import PostgresManager


async def create_admin(
    email: str,
    password: str,
    tg_id: int | None,
    username: str | None,
) -> int:
    async with postgres_lifespan() as (_, session_factory):
        user = await PostgresManager(session_factory).upsert_user(
            email=email,
            hashed_password=AuthManager.get_password_hash(password),
            tg_id=tg_id,
            username=username,
        )
    print(
        f"admin user ready: \nid={user.id} \nemail={user.email}"
        f" \ntg_id={user.tg_id} \nusername={user.username}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create (or reset the password of) the admin user",
    )
    parser.add_argument("--email", default="admin@octo.local")
    parser.add_argument("--password", default="admin")
    parser.add_argument("--tg-id", type=int, help="Telegram user id to link (lets the bot in)")
    parser.add_argument("--username", help="Telegram @username, display only")
    args = parser.parse_args()
    username = args.username.lstrip("@") if args.username else None
    return asyncio.run(
        create_admin(
            args.email,
            args.password,
            args.tg_id,
            username,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())

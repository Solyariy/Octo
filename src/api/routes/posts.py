"""The caller's posts, in lifecycle order: store urls, process every pending one, read one back.

`POST /save` → `POST /process/all` (claims them as a task) → `GET /posts/{post_id}`. User JWT.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from pydantic import Field
from starlette import status

from src.api.auth.dependencies import CurrentUserDep
from src.api.dependencies import OmniPipelineDep, PostgresManagerDep
from src.api.requests import InputPost
from src.db.postgres.schemas import Post
from src.services.schemas import ProcessingAccepted
from src.utils.annotations import StrUUID
from src.utils.logs import Logger
from src.utils.order import get_log_id

posts_router = APIRouter(tags=["posts"])


@posts_router.post("/save", response_model=list[StrUUID])
async def post_save(
        posts: Annotated[list[InputPost], Field(min_length=1)],
        user_info: CurrentUserDep,
        pg_manager: PostgresManagerDep,
) -> list[StrUUID]:
    Logger.info(
        "Saving posts",
        user_id=str(user_info.id),
        count=len(posts),
        platforms=sorted({p.platform for p in posts}),
    )
    inserted = await pg_manager.insert_posts_bulk(posts, user_info)
    return [str(p.id) for p in inserted]


@posts_router.post(
    "/process/all",
    response_model=ProcessingAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def post_process_all(
        response: Response,
        background_tasks: BackgroundTasks,
        user_info: CurrentUserDep,
        pg_manager: PostgresManagerDep,
        pipeline: OmniPipelineDep,
) -> ProcessingAccepted:
    log_id = get_log_id()
    task_id, posts = await pg_manager.claim_pending_posts(
        user_id=user_info.id,
        request_id=log_id,
    )
    accepted = ProcessingAccepted(
        log_id=log_id,
        task_id=str(task_id) if task_id else None,
        post_ids=[str(p.id) for p in posts],
    )
    if not posts:
        Logger.info("No pending posts to process", user_id=str(user_info.id))
        response.status_code = status.HTTP_200_OK
        return accepted

    background_tasks.add_task(
        pipeline.run,
        task_id,
        posts,
        user_info,
    )
    Logger.info(
        "Processing scheduled",
        user_id=str(user_info.id),
        task_id=str(task_id),
        posts=len(posts),
    )
    return accepted


@posts_router.get("/posts/{post_id}", response_model=Post)
async def get_post(
        post_id: UUID,
        user_info: CurrentUserDep,
        pg_manager: PostgresManagerDep,
) -> Post:
    post = await pg_manager.get_post(user_id=user_info.id, post_id=post_id)
    if post is None:
        # Same answer for "missing" and "someone else's", so ids leak nothing.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Post not found",
        )
    return post

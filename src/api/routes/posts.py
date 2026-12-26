"""The caller's posts, in lifecycle order: store urls, process every pending one, read one back.

`POST /save` → `POST /process/all` (claims them as a task) → `GET /posts/{post_id}`. User JWT.
The logic lives in `src.services.use_cases.posts.PostService`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import Field
from starlette import status

from src.api.auth.dependencies import CurrentUserDep
from src.api.dependencies import PostServiceDep
from src.db.postgres.schemas import Post
from src.services.schemas import InputPost, ProcessingAccepted
from src.utils.annotations import StrUUID

posts_router = APIRouter(tags=["posts"])


@posts_router.post("/save", response_model=list[StrUUID])
async def post_save(
        posts: Annotated[list[InputPost], Field(min_length=1)],
        user_info: CurrentUserDep,
        service: PostServiceDep,
) -> list[StrUUID]:
    inserted = await service.save(user_info, posts)
    return [str(p.id) for p in inserted]


@posts_router.post(
    "/process/all",
    response_model=ProcessingAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def post_process_all(
        response: Response,
        user_info: CurrentUserDep,
        service: PostServiceDep,
) -> ProcessingAccepted:
    accepted = await service.process_pending(user_info)
    if accepted.task_id is None:
        response.status_code = status.HTTP_200_OK
    return accepted


@posts_router.get("/posts/{post_id}", response_model=Post)
async def get_post(
        post_id: UUID,
        user_info: CurrentUserDep,
        service: PostServiceDep,
) -> Post:
    return await service.get(user_info, post_id)

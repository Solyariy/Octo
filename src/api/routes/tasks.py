"""`/api/tasks`: the processing batches `POST /process/all` and retries create (user JWT).

The logic lives in `src.services.use_cases.tasks.TaskService`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi_pagination import Params
from starlette import status

from src.api.auth.dependencies import CurrentUserDep
from src.api.dependencies import TaskServiceDep
from src.api.responses import TaskPage
from src.db.postgres.schemas import TaskDetail
from src.services.schemas import ProcessingAccepted

tasks_router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@tasks_router.get("", response_model=TaskPage)
async def list_tasks(
        user_info: CurrentUserDep,
        service: TaskServiceDep,
        params: Annotated[Params, Depends()],
) -> TaskPage:
    """The caller's tasks, newest first, with per-task counts and derived status."""
    raw = params.to_raw_params().as_limit_offset()
    items, total = await service.list_tasks(
        user_info,
        limit=raw.limit,
        offset=raw.offset,
    )
    return TaskPage.create(
        items,
        params=params,
        total=total,
    )


@tasks_router.get("/{task_id}", response_model=TaskDetail)
async def get_task(
        task_id: UUID,
        user_info: CurrentUserDep,
        service: TaskServiceDep,
) -> TaskDetail:
    """One task with every post and its outcome (status, failed stage, error) in this task."""
    return await service.get_detail(user_info, task_id)


@tasks_router.post(
    "/{task_id}/retry",
    response_model=ProcessingAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_task(
        task_id: UUID,
        user_info: CurrentUserDep,
        service: TaskServiceDep,
) -> ProcessingAccepted:
    """Re-run the task's posts that failed and are still `FAILED`, as a new task."""
    return await service.retry(user_info, task_id)

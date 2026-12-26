"""`TaskService`: the processing batches `PostService.process_pending` and retries create."""

from src.db.postgres.manager import PostgresManager
from src.db.postgres.schemas import Task, TaskDetail, UserInfo
from src.enums import ProcessingStatus
from src.services.errors import ConflictError, NotFoundError
from src.services.schemas import ProcessingAccepted
from src.services.use_cases.posts import PostService
from src.utils.annotations import StrUUID
from src.utils.logs import LoggerMixin
from src.utils.order import get_log_id

TASK_NOT_FOUND = "Task not found"


class TaskService(LoggerMixin):
    def __init__(self, pg_manager: PostgresManager, posts: PostService):
        self._pg = pg_manager
        self._posts = posts

    async def list_tasks(
            self,
            user: UserInfo,
            limit: int,
            offset: int,
    ) -> tuple[list[Task], int]:
        """The user's tasks, newest first, plus the user's total task count."""
        return await self._pg.list_tasks(
            user_id=user.id,
            limit=limit,
            offset=offset,
        )

    async def get_detail(self, user: UserInfo, task_id: StrUUID) -> TaskDetail:
        """One task with every post and its outcome in it; `NotFoundError` like `PostService.get`."""
        task = await self._pg.get_task_detail(user_id=user.id, task_id=task_id)
        if task is None:
            raise NotFoundError(TASK_NOT_FOUND)
        return task

    async def retry(self, user: UserInfo, task_id: StrUUID) -> ProcessingAccepted:
        """Re-run the task's posts that failed and are still `FAILED`, as a new task.

        `ConflictError` unless the task failed, or when none of its failed posts are left.
        """
        task = await self._pg.get_task(user_id=user.id, task_id=task_id)
        if task is None:
            raise NotFoundError(TASK_NOT_FOUND)
        if task.status != ProcessingStatus.FAILED:
            raise ConflictError(
                f"Only failed tasks can be retried; this one is {task.status}",
            )

        log_id = get_log_id()
        new_task_id, posts = await self._pg.claim_failed_task_posts(
            user_id=user.id,
            task_id=task_id,
            request_id=log_id,
        )
        if not posts:
            raise ConflictError("No failed posts left to retry")

        self._posts.start_task(
            new_task_id,
            posts,
            user,
        )
        self.log_info(
            "Retry scheduled",
            user_id=str(user.id),
            retry_of=str(task_id),
            task_id=str(new_task_id),
            posts=len(posts),
        )
        return ProcessingAccepted(
            log_id=log_id,
            task_id=str(new_task_id),
            post_ids=[str(p.id) for p in posts],
        )

import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.db.postgres.models import (
    MediaFilePostgres,
    PostPostgres,
    RecipeParsePostgres,
    ScraperStatusPostgres,
    TaskPostgres,
    TaskPostPostgres,
    UserPostgres,
)
from src.db.postgres.schemas import (
    InterruptedTask,
    MediaFile,
    Post,
    PostIdUrl,
    RecipeParseJob,
    ScraperStatus,
    Task,
    TaskDetail,
    TaskPost,
    TelegramSource,
    UserInfo,
)
from src.enums import Modality, Platform, ProcessingStatus, StorageBackend, WebhookStatus
from src.recipe_module.recipe.schemas import ParseResult
from src.services.schemas import InputPost
from src.utils.annotations import StrUUID
from src.utils.logs import LoggerMixin


class PostgresManager(LoggerMixin):
    """One short-lived session per statement, drawn from the app-scoped pool.

    Concurrency is capped by the engine pool (POSTGRES_POOL_SIZE), not by a
    semaphore of its own: an `asyncio.Semaphore` binds permanently to whichever
    event loop first contends on it, which breaks any later `asyncio.run()` in
    the same process.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._session_factory = session_factory

    async def __exec(self, stmt, commit: bool) -> Any:
        async with self._session_factory() as session:
            try:
                response = await session.execute(stmt)
            except Exception as e:
                await session.rollback()
                self.log_error("Statement execution failed", error=e)
                raise

            if commit:
                try:
                    await session.commit()
                except Exception as e:
                    await session.rollback()
                    self.log_error("Commit failed", error=e)
                    raise

            return response

    async def get_user_by_id(self, user_id: StrUUID) -> UserInfo:
        stmt = select(UserPostgres).where(UserPostgres.id == user_id)
        res = await self.__exec(stmt, commit=False)
        user = res.scalar_one()
        user = UserInfo.model_validate(user)
        return user

    async def get_user_by_email(self, user_email: str) -> UserInfo:
        stmt = select(UserPostgres).where(UserPostgres.email == user_email)
        res = await self.__exec(stmt, commit=False)
        user = res.scalar_one()
        user = UserInfo.model_validate(user)
        return user

    async def get_user_by_tg_id(self, tg_id: int) -> UserInfo | None:
        """The user linked to this Telegram account, or None when none is."""
        stmt = select(UserPostgres).where(UserPostgres.tg_id == tg_id)
        res = await self.__exec(stmt, commit=False)
        user = res.scalar_one_or_none()
        return UserInfo.model_validate(user) if user is not None else None

    async def get_user_for_auth(self, user_email: str) -> UserPostgres:
        stmt = select(UserPostgres).where(UserPostgres.email == user_email)
        res = await self.__exec(stmt, commit=False)
        user = res.scalar_one()
        return user

    async def upsert_user(
            self,
            email: str,
            hashed_password: str,
            tg_id: int | None = None,
            username: str | None = None,
    ) -> UserInfo:
        """Insert or reset the password; `tg_id`/`username` are written only when given."""
        tg_fields = {
            k: v for k, v in {"tg_id": tg_id, "username": username}.items() if v is not None
        }
        stmt = (
            insert(UserPostgres)
            .values(
                email=email,
                hashed_password=hashed_password,
                **tg_fields,
            )
            .on_conflict_do_update(
                index_elements=[UserPostgres.email],
                set_={"hashed_password": hashed_password, **tg_fields},
            )
            .returning(UserPostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return UserInfo.model_validate(res.scalar_one())

    async def insert_posts_bulk(
            self,
            posts: list[InputPost],
            user_info: UserInfo,
    ) -> list[Post]:
        """Insert as `PENDING`; urls this user already has are skipped, absent from the result."""
        stmt = (
            insert(PostPostgres)
            .values(
                [
                    {
                        "url": post.url,
                        "platform": post.platform,
                        "status": ProcessingStatus.PENDING,
                        "user_id": user_info.id,
                    }
                    for post in posts
                ]
            )
            .on_conflict_do_nothing()
            .returning(PostPostgres)
        )
        res = await self.__exec(stmt, commit=True)
        inserted = [Post.model_validate(r) for r in res.scalars()]
        self.log_info(
            "Posts inserted",
            user_id=str(user_info.id),
            received=len(posts),
            inserted=len(inserted),
            skipped_duplicates=len(posts) - len(inserted),
        )
        return inserted

    # --- posts sent to the Telegram bot, written by `UploadService` and `TelegramLoader` ---

    async def insert_post(
            self,
            user_id: StrUUID,
            url: str,
            platform: Platform,
            text: str | None = None,
            source: TelegramSource | None = None,
            media_group_id: str | None = None,
    ) -> Post | None:
        """Insert one `PENDING` post; None when the user already has this url."""
        stmt = (
            insert(PostPostgres)
            .values(
                user_id=user_id,
                url=url,
                platform=platform,
                status=ProcessingStatus.PENDING,
                text=text,
                source_data=source.model_dump(mode="json") if source else None,
                media_group_id=media_group_id,
            )
            .on_conflict_do_nothing()
            .returning(PostPostgres)
        )
        res = await self.__exec(stmt, commit=True)
        row = res.scalar_one_or_none()
        return Post.model_validate(row) if row is not None else None

    async def get_post_by_url(self, user_id: StrUUID, url: str) -> Post | None:
        stmt = select(PostPostgres).where(
            PostPostgres.user_id == user_id,
            PostPostgres.url == url,
        )
        res = await self.__exec(stmt, commit=False)
        row = res.scalar_one_or_none()
        return Post.model_validate(row) if row is not None else None

    async def get_post_by_media_group(
            self,
            user_id: StrUUID,
            media_group_id: str,
    ) -> Post | None:
        stmt = (
            select(PostPostgres)
            .where(
                PostPostgres.user_id == user_id,
                PostPostgres.media_group_id == media_group_id,
            )
            .order_by(PostPostgres.created_at)
            .limit(1)
        )
        res = await self.__exec(stmt, commit=False)
        row = res.scalar_one_or_none()
        return Post.model_validate(row) if row is not None else None

    async def set_post_source(self, post_id: StrUUID, source: TelegramSource) -> None:
        stmt = (
            update(PostPostgres)
            .where(PostPostgres.id == post_id)
            .values(source_data=source.model_dump(mode="json"))
        )
        await self.__exec(stmt, commit=True)

    async def append_post_files(
            self,
            post_id: StrUUID,
            source: TelegramSource,
            text: str | None,
    ) -> Post | None:
        """Add the files of `source` the post does not have yet and make it `PENDING` again.

        Its status message becomes the one of `source`; `text` is used only when the post has
        none. Returns None, changing nothing, while the post is `IN_PROCESS`.
        """
        async with self._session_factory() as session, session.begin():
            row = await session.scalar(
                select(PostPostgres).where(PostPostgres.id == post_id).with_for_update(),
            )
            if row is None or row.status == ProcessingStatus.IN_PROCESS:
                return None
            merged = TelegramSource.model_validate(row.source_data)
            known = {file.file_unique_id for file in merged.files}
            merged.files += [f for f in source.files if f.file_unique_id not in known]
            merged.status_message_id = source.status_message_id
            row.source_data = merged.model_dump(mode="json")
            row.text = row.text or text
            row.loaded_at = None
            row.status = ProcessingStatus.PENDING
            await session.flush()
            return Post.model_validate(row)

    async def claim_post(
            self,
            user_id: StrUUID,
            post_id: StrUUID,
            status: ProcessingStatus,
            request_id: str,
    ) -> tuple[UUID | None, list[Post]]:
        """Like `claim_pending_posts` for one post, and only while it is in `status`."""
        stmt = (
            update(PostPostgres)
            .where(
                PostPostgres.id == post_id,
                PostPostgres.user_id == user_id,
                PostPostgres.status == status,
            )
            .values(status=ProcessingStatus.IN_PROCESS)
            .returning(PostPostgres)
        )
        return await self._claim_as_task(
            stmt,
            user_id,
            request_id,
        )

    async def claim_pending_posts(
            self,
            user_id: StrUUID,
            request_id: str,
    ) -> tuple[UUID | None, list[Post]]:
        """Atomically move the user's `PENDING` posts to `IN_PROCESS` and record them as a task.

        One `UPDATE ... RETURNING`, so concurrent callers can never claim the same row.
        A non-empty claim inserts its `tasks` + `task_posts` rows in the same transaction.
        Returns `(task_id, posts)`; `task_id` is None when nothing was pending.
        """
        stmt = (
            update(PostPostgres)
            .where(
                PostPostgres.user_id == user_id,
                PostPostgres.status == ProcessingStatus.PENDING,
            )
            .values(status=ProcessingStatus.IN_PROCESS)
            .returning(PostPostgres)
        )
        return await self._claim_as_task(
            stmt,
            user_id,
            request_id,
        )

    async def claim_failed_task_posts(
            self,
            user_id: StrUUID,
            task_id: StrUUID,
            request_id: str,
    ) -> tuple[UUID | None, list[Post]]:
        """Re-claim the posts that failed in `task_id` and are still `FAILED`, as a new task.

        Posts that succeeded since (or were claimed by a concurrent retry) are skipped by the
        `status = FAILED` guard. Returns `(new_task_id, posts)`; None when nothing is left.
        """
        failed_in_task = select(TaskPostPostgres.post_id).where(
            TaskPostPostgres.task_id == task_id,
            TaskPostPostgres.status == ProcessingStatus.FAILED,
        )
        stmt = (
            update(PostPostgres)
            .where(
                PostPostgres.user_id == user_id,
                PostPostgres.status == ProcessingStatus.FAILED,
                PostPostgres.id.in_(failed_in_task),
            )
            .values(status=ProcessingStatus.IN_PROCESS)
            .returning(PostPostgres)
        )
        return await self._claim_as_task(
            stmt,
            user_id,
            request_id,
            retry_of=str(task_id),
        )

    async def _claim_as_task(
            self,
            claim_stmt,
            user_id: StrUUID,
            request_id: str,
            **log_context,
    ) -> tuple[UUID | None, list[Post]]:
        """Run a claiming `UPDATE ... RETURNING` and record a non-empty claim as a task."""
        task_id = None
        async with self._session_factory() as session:
            try:
                res = await session.execute(claim_stmt)
                claimed = [Post.model_validate(r) for r in res.scalars()]
                if claimed:
                    task_id = uuid.uuid4()
                    await session.execute(
                        insert(TaskPostgres).values(
                            id=task_id,
                            request_id=request_id,
                            user_id=user_id,
                        )
                    )
                    await session.execute(
                        insert(TaskPostPostgres).values(
                            [
                                {
                                    "task_id": task_id,
                                    "post_id": p.id,
                                    "status": ProcessingStatus.IN_PROCESS,
                                }
                                for p in claimed
                            ]
                        )
                    )
                await session.commit()
            except Exception as e:
                await session.rollback()
                self.log_error(
                    "Claiming posts failed",
                    error=e,
                    request_id=request_id,
                    **log_context,
                )
                raise

        self.log_info(
            "Posts claimed",
            user_id=str(user_id),
            request_id=request_id,
            task_id=str(task_id) if task_id else None,
            count=len(claimed),
            post_ids=[str(p.id) for p in claimed],
            **log_context,
        )
        return task_id, claimed

    async def finish_task(
            self,
            task_id: StrUUID,
            succeeded: list[UUID],
            failures: dict[UUID, tuple[str, str]],
    ) -> None:
        """Persist a task's outcome in one transaction: post statuses, per-task outcomes, counts.

        `failures` maps post id to `(stage, error)`.
        """
        async with self._session_factory() as session:
            try:
                for ids, status in (
                    (succeeded, ProcessingStatus.SUCCESS),
                    (list(failures), ProcessingStatus.FAILED),
                ):
                    if ids:
                        await session.execute(
                            update(PostPostgres)
                            .where(PostPostgres.id.in_(ids))
                            .values(status=status)
                        )
                rows = [
                    {
                        "task_id": task_id,
                        "post_id": post_id,
                        "status": ProcessingStatus.SUCCESS,
                        "stage": None,
                        "error": None,
                    }
                    for post_id in succeeded
                ] + [
                    {
                        "task_id": task_id,
                        "post_id": post_id,
                        "status": ProcessingStatus.FAILED,
                        "stage": stage,
                        "error": error,
                    }
                    for post_id, (stage, error) in failures.items()
                ]
                if rows:
                    # ORM bulk UPDATE by primary key (task_id, post_id).
                    await session.execute(update(TaskPostPostgres), rows)
                await session.execute(
                    update(TaskPostgres)
                    .where(TaskPostgres.id == task_id)
                    .values(success_count=len(succeeded), failed_count=len(failures))
                )
                await session.commit()
            except Exception as e:
                await session.rollback()
                self.log_error(
                    "Finishing task failed",
                    error=e,
                    task_id=str(task_id),
                )
                raise
        self.log_info(
            "Task finished",
            task_id=str(task_id),
            succeeded=len(succeeded),
            failed=len(failures),
        )

    async def resume_interrupted_tasks(self) -> list[InterruptedTask]:
        """Tasks with posts still `IN_PROCESS`, oldest first, each `resume_count` incremented.

        `finish_task` writes all of a task's outcomes at once, so an interrupted task has every
        post still `IN_PROCESS`. Call it only before this process starts any task of its own.
        """
        unfinished = select(TaskPostPostgres.task_id).where(
            TaskPostPostgres.status == ProcessingStatus.IN_PROCESS,
        )
        stmt = (
            update(TaskPostgres)
            .where(TaskPostgres.id.in_(unfinished))
            .values(resume_count=TaskPostgres.resume_count + 1)
            .returning(TaskPostgres)
        )
        res = await self.__exec(stmt, commit=True)
        interrupted = []
        for task in sorted(res.scalars(), key=lambda t: t.created_at):
            detail = await self.get_task_detail(user_id=task.user_id, task_id=task.id)
            interrupted.append(
                InterruptedTask(
                    id=task.id,
                    request_id=task.request_id,
                    resume_count=task.resume_count,
                    user=await self.get_user_by_id(task.user_id),
                    posts=[item.post for item in detail.posts],
                )
            )
        return interrupted

    async def mark_post_loaded(self, post_id: StrUUID, text: str | None) -> Post:
        """Store the caption and set `loaded_at`; call it once every media file is stored."""
        stmt = (
            update(PostPostgres)
            .where(PostPostgres.id == post_id)
            .values(text=text, loaded_at=func.now())
            .returning(PostPostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return Post.model_validate(res.scalar_one())

    @staticmethod
    def _task_select():
        total = (
            select(func.count())
            .where(TaskPostPostgres.task_id == TaskPostgres.id)
            .correlate(TaskPostgres)
            .scalar_subquery()
            .label("total_count")
        )
        return select(TaskPostgres, total)

    @staticmethod
    def _to_task(task: TaskPostgres, total_count: int) -> Task:
        return Task(
            id=task.id,
            request_id=task.request_id,
            user_id=task.user_id,
            created_at=task.created_at,
            total_count=total_count,
            success_count=task.success_count,
            failed_count=task.failed_count,
        )

    async def list_tasks(
            self,
            user_id: StrUUID,
            limit: int,
            offset: int,
    ) -> tuple[list[Task], int]:
        """The user's tasks, newest first, plus the user's total task count."""
        stmt = (
            self._task_select()
            .where(TaskPostgres.user_id == user_id)
            .order_by(TaskPostgres.created_at.desc(), TaskPostgres.id)
            .limit(limit)
            .offset(offset)
        )
        res = await self.__exec(stmt, commit=False)
        items = [self._to_task(task, total) for task, total in res.all()]
        count_stmt = select(func.count()).where(TaskPostgres.user_id == user_id)
        total = (await self.__exec(count_stmt, commit=False)).scalar_one()
        return items, total

    async def get_task(self, user_id: StrUUID, task_id: StrUUID) -> Task | None:
        """The task, or None when it does not exist or belongs to another user."""
        stmt = self._task_select().where(
            TaskPostgres.id == task_id,
            TaskPostgres.user_id == user_id,
        )
        res = await self.__exec(stmt, commit=False)
        row = res.one_or_none()
        return self._to_task(*row) if row is not None else None

    async def get_task_detail(
            self,
            user_id: StrUUID,
            task_id: StrUUID,
    ) -> TaskDetail | None:
        """The task with every post and its outcome in this task; None like `get_task`."""
        task = await self.get_task(user_id=user_id, task_id=task_id)
        if task is None:
            return None
        stmt = (
            select(TaskPostPostgres, PostPostgres)
            .join(PostPostgres, PostPostgres.id == TaskPostPostgres.post_id)
            .where(TaskPostPostgres.task_id == task_id)
            .order_by(PostPostgres.created_at, PostPostgres.id)
        )
        res = await self.__exec(stmt, commit=False)
        posts = [
            TaskPost(
                post=Post.model_validate(post),
                status=task_post.status,
                stage=task_post.stage,
                error=task_post.error,
            )
            for task_post, post in res.all()
        ]
        return TaskDetail(**task.model_dump(exclude={"status"}), posts=posts)

    async def get_post(self, user_id: StrUUID, post_id: StrUUID) -> Post | None:
        """The post, or None when it does not exist or belongs to another user."""
        stmt = select(PostPostgres).where(
            PostPostgres.id == post_id,
            PostPostgres.user_id == user_id,
        )
        res = await self.__exec(stmt, commit=False)
        row = res.scalar_one_or_none()
        return Post.model_validate(row) if row is not None else None

    async def get_posts_by_ids(
            self,
            user_id: StrUUID,
            ids: list[StrUUID],
    ) -> dict[UUID, Post]:
        """The user's posts among `ids`, keyed by id; ids of other users' posts are dropped."""
        if not ids:
            return {}
        stmt = select(PostPostgres).where(
            PostPostgres.id.in_(ids),
            PostPostgres.user_id == user_id,
        )
        res = await self.__exec(stmt, commit=False)
        return {row.id: Post.model_validate(row) for row in res.scalars()}

    async def get_posts_by_status(self, status: ProcessingStatus) -> list[Post]:
        """Every user's posts in `status`; maintenance use (e.g. `cli.qdrant_backfill`)."""
        stmt = select(PostPostgres).where(PostPostgres.status == status)
        res = await self.__exec(stmt, commit=False)
        return [Post.model_validate(row) for row in res.scalars()]

    async def get_media_file_by_id_bulk(self, ids: list[StrUUID]) -> list[PostIdUrl]:
        stmt = select(PostPostgres.id, PostPostgres.url).where(PostPostgres.id.in_(ids))
        res = await self.__exec(stmt, commit=False)
        return [PostIdUrl.model_validate(r) for r in res.all()]

    # --- media_files: stored originals + thumbnails, written by `MediaService` ---

    async def upsert_media_file(
            self,
            post_id: UUID,
            modality: Modality,
            media_index: int,
            storage: StorageBackend,
            storage_key: str,
            size_bytes: int,
            mime_type: str | None = None,
            width: int | None = None,
            height: int | None = None,
            duration_s: float | None = None,
            thumb_key: str | None = None,
            telegram_file_unique_id: str | None = None,
    ) -> MediaFile:
        """Insert, or replace every stored field of the post's existing `media_index` item."""
        fields = {
            "modality": modality,
            "storage": storage,
            "storage_key": storage_key,
            "size_bytes": size_bytes,
            "mime_type": mime_type,
            "width": width,
            "height": height,
            "duration_s": duration_s,
            "thumb_key": thumb_key,
            "telegram_file_unique_id": telegram_file_unique_id,
        }
        stmt = (
            insert(MediaFilePostgres)
            .values(
                post_id=post_id,
                media_index=media_index,
                **fields,
            )
            .on_conflict_do_update(
                constraint="media_files_post_id_media_index_key",
                set_=fields,
            )
            .returning(MediaFilePostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return MediaFile.model_validate(res.scalar_one())

    async def get_media_files_by_post(self, post_id: StrUUID) -> list[MediaFile]:
        """The post's items in their original order."""
        stmt = (
            select(MediaFilePostgres)
            .where(MediaFilePostgres.post_id == post_id)
            .order_by(MediaFilePostgres.media_index)
        )
        res = await self.__exec(stmt, commit=False)
        return [MediaFile.model_validate(row) for row in res.scalars()]

    async def delete_media_files_by_post(self, post_id: StrUUID) -> list[MediaFile]:
        """Delete the post's rows and return them, so the caller can remove the stored objects."""
        stmt = (
            delete(MediaFilePostgres)
            .where(MediaFilePostgres.post_id == post_id)
            .returning(MediaFilePostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return [MediaFile.model_validate(row) for row in res.scalars()]

    async def upsert_scraper_status(
            self,
            platform: Platform,
            status: ProcessingStatus,
    ) -> ScraperStatus:
        """Record the outcome of the platform's latest scraper request (one row per platform)."""
        stmt = (
            insert(ScraperStatusPostgres)
            .values(platform=platform, last_request_status=status)
            .on_conflict_do_update(
                index_elements=[ScraperStatusPostgres.platform],
                set_={"last_request_status": status, "updated_at": func.now()},
            )
            .returning(ScraperStatusPostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return ScraperStatus.model_validate(res.scalar_one())

    # --- recipe_parses: jobs behind `POST /api/recipes/parse`, run by `RecipeParseWorker` ---

    async def insert_recipe_parse(
            self,
            *,
            url: str,
            shortcode: str,
            config: str,
            callback_url: str,
            external_id: str | None,
            force_av: bool,
            force: bool,
            request_id: str,
    ) -> RecipeParseJob:
        stmt = (
            insert(RecipeParsePostgres)
            .values(
                url=url,
                shortcode=shortcode,
                config=config,
                callback_url=callback_url,
                external_id=external_id,
                force_av=force_av,
                force=force,
                status=ProcessingStatus.PENDING,
                webhook_status=WebhookStatus.PENDING,
                request_id=request_id,
            )
            .returning(RecipeParsePostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return RecipeParseJob.model_validate(res.scalar_one())

    async def claim_next_recipe_parse(self) -> RecipeParseJob | None:
        """Oldest `PENDING` job → `IN_PROCESS` in one `UPDATE ... RETURNING` (SKIP LOCKED)."""
        oldest = (
            select(RecipeParsePostgres.id)
            .where(RecipeParsePostgres.status == ProcessingStatus.PENDING)
            .order_by(RecipeParsePostgres.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        stmt = (
            update(RecipeParsePostgres)
            .where(RecipeParsePostgres.id == oldest)
            .values(status=ProcessingStatus.IN_PROCESS, started_at=func.now())
            .returning(RecipeParsePostgres)
        )
        res = await self.__exec(stmt, commit=True)
        row = res.scalar_one_or_none()
        return RecipeParseJob.model_validate(row) if row else None

    async def finish_recipe_parse(
            self,
            job_id: StrUUID,
            *,
            status: ProcessingStatus,
            result: ParseResult | None = None,
            error: str | None = None,
            reused_from: StrUUID | None = None,
    ) -> RecipeParseJob:
        recipe = result.recipe if result else None
        stmt = (
            update(RecipeParsePostgres)
            .where(RecipeParsePostgres.id == job_id)
            .values(
                status=status,
                result=result.model_dump(mode="json") if result else None,
                recipe=recipe.model_dump(mode="json") if recipe else None,
                error=error,
                reused_from=reused_from,
                finished_at=func.now(),
            )
            .returning(RecipeParsePostgres)
        )
        res = await self.__exec(stmt, commit=True)
        return RecipeParseJob.model_validate(res.scalar_one())

    async def set_recipe_webhook_outcome(
            self,
            job_id: StrUUID,
            *,
            status: WebhookStatus,
            attempts: int,
            error: str | None,
    ) -> None:
        stmt = (
            update(RecipeParsePostgres)
            .where(RecipeParsePostgres.id == job_id)
            .values(
                webhook_status=status,
                webhook_attempts=RecipeParsePostgres.webhook_attempts + attempts,
                webhook_error=error,
            )
        )
        await self.__exec(stmt, commit=True)

    async def get_recipe_parse(self, job_id: StrUUID) -> RecipeParseJob | None:
        stmt = select(RecipeParsePostgres).where(RecipeParsePostgres.id == job_id)
        res = await self.__exec(stmt, commit=False)
        row = res.scalar_one_or_none()
        return RecipeParseJob.model_validate(row) if row else None

    async def find_reusable_recipe_parse(
            self,
            *,
            shortcode: str,
            config: str,
            force_av: bool,
    ) -> RecipeParseJob | None:
        """Latest successful parse of the same reel with the same config and `force_av`."""
        stmt = (
            select(RecipeParsePostgres)
            .where(
                RecipeParsePostgres.shortcode == shortcode,
                RecipeParsePostgres.config == config,
                RecipeParsePostgres.force_av == force_av,
                RecipeParsePostgres.status == ProcessingStatus.SUCCESS,
                RecipeParsePostgres.result.is_not(None),
            )
            .order_by(RecipeParsePostgres.finished_at.desc())
            .limit(1)
        )
        res = await self.__exec(stmt, commit=False)
        row = res.scalar_one_or_none()
        return RecipeParseJob.model_validate(row) if row else None

    async def requeue_stale_recipe_parses(self) -> int:
        """`IN_PROCESS` → `PENDING`: only a crashed or stopped worker leaves a job there."""
        stmt = (
            update(RecipeParsePostgres)
            .where(RecipeParsePostgres.status == ProcessingStatus.IN_PROCESS)
            .values(status=ProcessingStatus.PENDING, started_at=None)
            .returning(RecipeParsePostgres.id)
        )
        res = await self.__exec(stmt, commit=True)
        return len(res.all())

    async def list_undelivered_recipe_parses(self) -> list[RecipeParseJob]:
        """Finished jobs whose webhook was never attempted to the end (`webhook_status=pending`)."""
        stmt = (
            select(RecipeParsePostgres)
            .where(
                RecipeParsePostgres.status.in_(
                    [ProcessingStatus.SUCCESS, ProcessingStatus.FAILED],
                ),
                RecipeParsePostgres.webhook_status == WebhookStatus.PENDING,
            )
            .order_by(RecipeParsePostgres.finished_at)
        )
        res = await self.__exec(stmt, commit=False)
        return [RecipeParseJob.model_validate(r) for r in res.scalars()]

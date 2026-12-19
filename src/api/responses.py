"""Pagination wrappers only the API uses; the items come from `src.db.postgres.schemas` and
`src.services.schemas`."""

from fastapi_pagination import Page
from fastapi_pagination.customization import CustomizedPage, UseIncludeTotal, UseName

from src.db.postgres.schemas import Task
from src.services.schemas import SearchHit

# No total: every point "matches" a semantic query, so a count would be meaningless.
SearchPage = CustomizedPage[
    Page[SearchHit], UseIncludeTotal(include_total=False), UseName("SearchPage")
]

TaskPage = CustomizedPage[Page[Task], UseName("TaskPage")]

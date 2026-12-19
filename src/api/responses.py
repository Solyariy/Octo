"""Response shapes only the API uses; shared ones come from `src.db.postgres.schemas` and
`src.services.schemas`."""

from fastapi_pagination import Page
from fastapi_pagination.customization import CustomizedPage, UseIncludeTotal, UseName
from pydantic import BaseModel

from src.db.postgres.schemas import Post, Task
from src.enums import Modality


class SearchHit(BaseModel):
    """One post ranked by its best-matching point (caption, image or video)."""

    post: Post
    score: float
    modality: Modality
    media_index: int


# No total: every point "matches" a semantic query, so a count would be meaningless.
SearchPage = CustomizedPage[
    Page[SearchHit], UseIncludeTotal(include_total=False), UseName("SearchPage")
]

TaskPage = CustomizedPage[Page[Task], UseName("TaskPage")]


class PipelineConfigInfo(BaseModel):
    """One named config from `pipeline-configs.yaml`, usable as `config` in a parse request."""

    name: str
    keywords: list[str]
    kind: str
    components: dict[str, str]

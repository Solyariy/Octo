"""Object key layout of the media store.

`media/<user_id>/<YYYY-MM>/<post_id>_<modality>_<media_index:02d><suffix>` for originals and the
same path under `thumbs/` with `.jpg` for thumbnails. `media_index` is the
item's position in the post; the modality is only there for reading. Keys are deterministic, so storing an item again overwrites it.
"""

import re
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath
from uuid import UUID

from src.enums import Modality

DEFAULT_SUFFIX = ".bin"
THUMB_SUFFIX = ".jpg"
_SUFFIX_RE = re.compile(r"^\.[a-z0-9]{1,8}$")


class MediaRoot(StrEnum):
    MEDIA = "media"
    THUMBS = "thumbs"


def normalize_suffix(suffix: str | None) -> str:
    """Lower-case `.ext`; anything empty or unusual becomes `.bin`."""
    if not suffix:
        return DEFAULT_SUFFIX
    suffix = suffix.lower()
    if not suffix.startswith("."):
        suffix = f".{suffix}"
    return suffix if _SUFFIX_RE.match(suffix) else DEFAULT_SUFFIX


def media_key(
        user_id: UUID,
        post_id: UUID,
        post_created_at: datetime,
        modality: Modality,
        media_index: int,
        suffix: str | None,
) -> str:
    name = f"{post_id}_{modality}_{media_index:02d}{normalize_suffix(suffix)}"
    return f"{MediaRoot.MEDIA}/{user_id}/{post_created_at:%Y-%m}/{name}"


def thumb_key(key: str) -> str:
    """The thumbnail key of an original's `media_key`."""
    path = PurePosixPath(key)
    if path.parts[0] != MediaRoot.MEDIA:
        raise ValueError(f"Not a media key: {key!r}")
    return str(
        PurePosixPath(MediaRoot.THUMBS, *path.parts[1:]).with_suffix(THUMB_SUFFIX),
    )

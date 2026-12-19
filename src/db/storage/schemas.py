from pydantic import BaseModel


class StoredObject(BaseModel):
    """An object as the store holds it after a put."""

    key: str
    size: int
    e_tag: str | None = None

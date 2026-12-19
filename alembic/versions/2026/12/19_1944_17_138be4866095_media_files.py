"""media_files

Revision ID: 138be4866095
Revises: bc73ed48363e
Create Date: 2026-12-19 19:44:17.352819

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "138be4866095"
down_revision: Union[str, Sequence[str], None] = "bc73ed48363e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# New types: `create_table` creates them, `downgrade` drops them explicitly.
modality = postgresql.ENUM(
    "text",
    "image",
    "video",
    name="modality",
)
storage_backend = postgresql.ENUM(
    "local",
    "gdrive",
    name="storagebackend",
)


def upgrade() -> None:
    """Upgrade schema."""
    # The new value is not used inside this transaction, which PG 12+ allows.
    op.execute("ALTER TYPE platform ADD VALUE IF NOT EXISTS 'telegram'")
    op.create_table(
        "media_files",
        sa.Column(
            "id",
            sa.UUID(),
            nullable=False,
        ),
        sa.Column(
            "post_id",
            sa.UUID(),
            nullable=False,
        ),
        sa.Column(
            "media_index",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "modality",
            modality,
            nullable=False,
        ),
        sa.Column(
            "storage",
            storage_backend,
            nullable=False,
        ),
        sa.Column(
            "storage_key",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "mime_type",
            sa.String(),
            nullable=True,
        ),
        sa.Column(
            "size_bytes",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "width",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "height",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "duration_s",
            sa.Float(),
            nullable=True,
        ),
        sa.Column(
            "thumb_key",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "telegram_file_unique_id",
            sa.String(),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["posts.id"],
            name="media_files_post_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="media_files_pkey"),
        sa.UniqueConstraint(
            "post_id",
            "modality",
            "media_index",
            name="media_files_post_id_modality_media_index_key",
        ),
        sa.UniqueConstraint(
            "storage",
            "storage_key",
            name="media_files_storage_storage_key_key",
        ),
    )
    op.create_index(
        "ix_media_files_telegram_file_unique_id",
        "media_files",
        ["telegram_file_unique_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_media_files_telegram_file_unique_id",
        table_name="media_files",
    )
    op.drop_table("media_files")
    storage_backend.drop(op.get_bind(), checkfirst=True)
    modality.drop(op.get_bind(), checkfirst=True)
    # Postgres cannot drop an enum value, so 'telegram' stays in the `platform` type.

"""recipe_parses

Revision ID: 5c3e9a71d2b4
Revises: 187e6b804ab9
Create Date: 2026-12-03 12:20:02.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c3e9a71d2b4"
down_revision: Union[str, Sequence[str], None] = "187e6b804ab9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Exists already (init revision); reuse it rather than CREATE TYPE again.
processing_status = postgresql.ENUM(
    "pending",
    "in_process",
    "success",
    "failed",
    name="processingstatus",
    create_type=False,
)
webhook_status = postgresql.ENUM(
    "pending",
    "delivered",
    "failed",
    name="webhookstatus",
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "recipe_parses",
        sa.Column(
            "id",
            sa.UUID(),
            nullable=False,
        ),
        sa.Column(
            "url",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "shortcode",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "config",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "force_av",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "force",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "callback_url",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "external_id",
            sa.String(),
            nullable=True,
        ),
        sa.Column(
            "status",
            processing_status,
            nullable=False,
        ),
        sa.Column(
            "result",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "recipe",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "error",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "reused_from",
            sa.UUID(),
            nullable=True,
        ),
        sa.Column(
            "webhook_status",
            webhook_status,
            nullable=False,
        ),
        sa.Column(
            "webhook_attempts",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "webhook_error",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "request_id",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(),
            nullable=True,
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id", name="recipe_parses_pkey"),
    )
    op.create_index(
        op.f("ix_recipe_parses_shortcode"),
        "recipe_parses",
        ["shortcode"],
        unique=False,
    )
    op.create_index(
        op.f("ix_recipe_parses_status"),
        "recipe_parses",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_recipe_parses_request_id"),
        "recipe_parses",
        ["request_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_recipe_parses_request_id"), table_name="recipe_parses")
    op.drop_index(op.f("ix_recipe_parses_status"), table_name="recipe_parses")
    op.drop_index(op.f("ix_recipe_parses_shortcode"), table_name="recipe_parses")
    op.drop_table("recipe_parses")
    webhook_status.drop(op.get_bind(), checkfirst=True)

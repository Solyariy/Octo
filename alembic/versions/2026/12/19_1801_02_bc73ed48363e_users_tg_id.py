"""users_tg_id

Revision ID: bc73ed48363e
Revises: 5c3e9a71d2b4
Create Date: 2026-12-19 18:01:02.172277

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "bc73ed48363e"
down_revision: Union[str, Sequence[str], None] = "5c3e9a71d2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column(
            "tg_id",
            sa.BigInteger(),
            nullable=True,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "username",
            sa.String(),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "users_tg_id_key",
        "users",
        ["tg_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "users_tg_id_key",
        "users",
        type_="unique",
    )
    op.drop_column("users", "username")
    op.drop_column("users", "tg_id")

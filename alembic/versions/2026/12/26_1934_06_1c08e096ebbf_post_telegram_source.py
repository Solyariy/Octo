"""post_telegram_source

Revision ID: 1c08e096ebbf
Revises: 19b3c5ef24e7
Create Date: 2026-12-26 19:34:06.785402

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '1c08e096ebbf'
down_revision: Union[str, Sequence[str], None] = '19b3c5ef24e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('posts', sa.Column('source_data', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('posts', sa.Column('media_group_id', sa.String(), nullable=True))
    op.create_index(op.f('ix_posts_media_group_id'), 'posts', ['media_group_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_posts_media_group_id'), table_name='posts')
    op.drop_column('posts', 'media_group_id')
    op.drop_column('posts', 'source_data')

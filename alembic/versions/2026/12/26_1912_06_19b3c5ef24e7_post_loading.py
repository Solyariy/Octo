"""post_loading

Revision ID: 19b3c5ef24e7
Revises: 138be4866095
Create Date: 2026-12-26 19:12:06.085977

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '19b3c5ef24e7'
down_revision: Union[str, Sequence[str], None] = '138be4866095'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f('media_files_post_id_modality_media_index_key'), 'media_files', type_='unique')
    op.create_unique_constraint('media_files_post_id_media_index_key', 'media_files', ['post_id', 'media_index'])
    op.add_column('posts', sa.Column('text', sa.Text(), nullable=True))
    op.add_column('posts', sa.Column('loaded_at', sa.DateTime(), nullable=True))
    op.drop_constraint(op.f('posts_url_key'), 'posts', type_='unique')
    op.create_unique_constraint('posts_user_id_url_key', 'posts', ['user_id', 'url'])
    op.add_column('tasks', sa.Column('resume_count', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    """Downgrade schema.

    Fails while two users have saved the same url.
    """
    op.drop_column('tasks', 'resume_count')
    op.drop_constraint('posts_user_id_url_key', 'posts', type_='unique')
    op.create_unique_constraint(op.f('posts_url_key'), 'posts', ['url'], postgresql_nulls_not_distinct=False)
    op.drop_column('posts', 'loaded_at')
    op.drop_column('posts', 'text')
    op.drop_constraint('media_files_post_id_media_index_key', 'media_files', type_='unique')
    op.create_unique_constraint(op.f('media_files_post_id_modality_media_index_key'), 'media_files', ['post_id', 'modality', 'media_index'], postgresql_nulls_not_distinct=False)

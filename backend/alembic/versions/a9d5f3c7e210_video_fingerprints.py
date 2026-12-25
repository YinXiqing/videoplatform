"""add video_fingerprints table (perceptual hash dedup)

Revision ID: a9d5f3c7e210
Revises: c4e1a8d2f0b3
Create Date: 2026-12-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'a9d5f3c7e210'
down_revision: Union[str, None] = 'c4e1a8d2f0b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'video_fingerprints',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('video_id', sa.Integer(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('phash', sa.String(16), nullable=False),
        sa.Column('banned', sa.Boolean(), nullable=True),
    )
    op.create_foreign_key('fk_fingerprint_video', 'video_fingerprints', 'videos',
                          ['video_id'], ['id'], ondelete='CASCADE')
    op.create_index('ix_video_fingerprints_video_id', 'video_fingerprints', ['video_id'])
    op.create_index('ix_video_fingerprints_banned', 'video_fingerprints', ['banned'])
    op.create_unique_constraint('uq_fp_video_position', 'video_fingerprints', ['video_id', 'position'])


def downgrade() -> None:
    op.drop_constraint('uq_fp_video_position', 'video_fingerprints', type_='unique')
    op.drop_index('ix_video_fingerprints_banned', table_name='video_fingerprints')
    op.drop_index('ix_video_fingerprints_video_id', table_name='video_fingerprints')
    op.drop_constraint('fk_fingerprint_video', 'video_fingerprints', type_='foreignkey')
    op.drop_table('video_fingerprints')

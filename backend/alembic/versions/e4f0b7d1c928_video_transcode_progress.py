"""add videos.transcode_progress (0-100, 100 when hls ready)

Revision ID: e4f0b7d1c928
Revises: d3e9a6c0b724
Create Date: 2026-12-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e4f0b7d1c928'
down_revision: Union[str, None] = 'd3e9a6c0b724'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('videos', sa.Column(
        'transcode_progress', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('videos', 'transcode_progress')

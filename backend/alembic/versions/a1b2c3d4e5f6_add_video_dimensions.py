"""add videos.width/height (orientation detection)

Revision ID: a1b2c3d4e5f6
Revises: f1c2d3e4a5b6
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = 'f1c2d3e4a5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('videos', sa.Column('width', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('videos', sa.Column('height', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('videos', 'height')
    op.drop_column('videos', 'width')

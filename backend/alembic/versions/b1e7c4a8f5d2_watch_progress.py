"""add watch_history.progress_seconds (playback progress)

Revision ID: b1e7c4a8f5d2
Revises: a9d5f3c7e210
Create Date: 2026-12-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'b1e7c4a8f5d2'
down_revision: Union[str, None] = 'a9d5f3c7e210'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('watch_history', sa.Column(
        'progress_seconds', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('watch_history', 'progress_seconds')

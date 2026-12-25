"""drop videos.is_scraped (dead column: always False, hotlink playback path removed)

Revision ID: d3e9a6c0b724
Revises: c2d8f5b9a613
Create Date: 2026-12-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'd3e9a6c0b724'
down_revision: Union[str, None] = 'c2d8f5b9a613'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column('videos', 'is_scraped')


def downgrade() -> None:
    op.add_column('videos', sa.Column('is_scraped', sa.Boolean(), nullable=True))

"""add scraped_videos.resolution

Revision ID: f1c2d3e4a5b6
Revises: e4f0b7d1c928
Create Date: 2026-12-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'f1c2d3e4a5b6'
down_revision: Union[str, None] = 'e4f0b7d1c928'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('scraped_videos', sa.Column(
        'resolution', sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column('scraped_videos', 'resolution')

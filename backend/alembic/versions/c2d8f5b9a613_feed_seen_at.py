"""add users.feed_seen_at (subscription feed unread marker)

Revision ID: c2d8f5b9a613
Revises: b1e7c4a8f5d2
Create Date: 2026-12-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c2d8f5b9a613'
down_revision: Union[str, None] = 'b1e7c4a8f5d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('feed_seen_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'feed_seen_at')

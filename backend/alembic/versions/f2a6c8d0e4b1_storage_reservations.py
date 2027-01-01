"""Track active media storage reservations.

Revision ID: f2a6c8d0e4b1
Revises: e1a3c6d9f012
Create Date: 2027-01-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2a6c8d0e4b1"
down_revision: Union[str, None] = "e1a3c6d9f012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "videos",
        sa.Column("storage_reservation_token", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "scrape_attempts",
        sa.Column("storage_reservation_token", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scrape_attempts", "storage_reservation_token")
    op.drop_column("videos", "storage_reservation_token")

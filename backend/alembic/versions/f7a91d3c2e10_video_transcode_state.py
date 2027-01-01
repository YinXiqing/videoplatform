"""track video transcode lifecycle and failures

Revision ID: f7a91d3c2e10
Revises: c8f3a2d1b594
Create Date: 2027-01-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7a91d3c2e10"
down_revision: Union[str, None] = "c8f3a2d1b594"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "videos",
        sa.Column(
            "transcode_status",
            sa.String(length=20),
            nullable=False,
            server_default="not_required",
        ),
    )
    op.add_column("videos", sa.Column("transcode_error", sa.Text(), nullable=True))
    op.execute(
        "UPDATE videos SET transcode_status = 'ready' WHERE hls_ready = true"
    )


def downgrade() -> None:
    op.drop_column("videos", "transcode_error")
    op.drop_column("videos", "transcode_status")

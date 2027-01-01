"""add scrape pipeline state and attempts

Revision ID: b7d2e8f1a493
Revises: a1b2c3d4e5f6
Create Date: 2026-12-28

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7d2e8f1a493"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("scraped_videos", sa.Column("pipeline_state", sa.String(length=30), nullable=False, server_default="discovered"))
    op.add_column("scraped_videos", sa.Column("error_code", sa.String(length=50), nullable=True))
    op.add_column("scraped_videos", sa.Column("error_message", sa.Text(), nullable=True))
    op.create_index("ix_scraped_videos_pipeline_state", "scraped_videos", ["pipeline_state"], unique=False)

    op.create_table(
        "scrape_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scraped_id", sa.Integer(), nullable=False),
        sa.Column("phase", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="running"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["scraped_id"], ["scraped_videos.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_scrape_attempts_scraped_id", "scrape_attempts", ["scraped_id"], unique=False)
    op.create_index("ix_scrape_attempts_status", "scrape_attempts", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_scrape_attempts_status", table_name="scrape_attempts")
    op.drop_index("ix_scrape_attempts_scraped_id", table_name="scrape_attempts")
    op.drop_table("scrape_attempts")
    op.drop_index("ix_scraped_videos_pipeline_state", table_name="scraped_videos")
    op.drop_column("scraped_videos", "error_message")
    op.drop_column("scraped_videos", "error_code")
    op.drop_column("scraped_videos", "pipeline_state")

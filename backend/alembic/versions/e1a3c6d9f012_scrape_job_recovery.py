"""Track queued downloads and worker heartbeats.

Revision ID: e1a3c6d9f012
Revises: f7a91d3c2e10
Create Date: 2027-01-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e1a3c6d9f012"
down_revision: Union[str, None] = "f7a91d3c2e10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("scraped_videos", sa.Column("download_queued_at", sa.DateTime(), nullable=True))
    op.add_column("scrape_attempts", sa.Column("heartbeat_at", sa.DateTime(), nullable=True))
    op.execute(
        "UPDATE scrape_attempts SET heartbeat_at = started_at WHERE status = 'running'"
    )
    op.execute(
        "UPDATE scraped_videos SET download_queued_at = scraped_at "
        "WHERE download_status = 'downloading' AND pipeline_state = 'queued'"
    )
    op.create_index(
        "ix_scraped_videos_download_queue",
        "scraped_videos",
        ["download_status", "download_queued_at"],
    )
    op.create_index(
        "ix_scrape_attempts_status_heartbeat",
        "scrape_attempts",
        ["status", "heartbeat_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_scrape_attempts_status_heartbeat", table_name="scrape_attempts")
    op.drop_index("ix_scraped_videos_download_queue", table_name="scraped_videos")
    op.drop_column("scrape_attempts", "heartbeat_at")
    op.drop_column("scraped_videos", "download_queued_at")

"""drop scrape_sources and scraped_videos.source_id (subscription sources removed)

Revision ID: d4e5f6a7b8c9
Revises: f2a6c8d0e4b1
Create Date: 2027-01-01

订阅来源调度功能已移除；单条/批量抓取仍使用 scraped_videos 与
scrape_attempts（保留 canonical_url 与 scrape_attempts）。仅删除
scrape_sources 表及 scraped_videos.source_id 关联列/约束/索引。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "f2a6c8d0e4b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 丢掉 scraped_videos.source_id 及其 FK/索引（先约束后列）
    op.drop_constraint(
        "fk_scraped_videos_source_id", "scraped_videos", type_="foreignkey"
    )
    op.drop_index("ix_scraped_videos_source_id", table_name="scraped_videos")
    op.drop_column("scraped_videos", "source_id")
    # 丢弃来源表
    op.drop_index("ix_scrape_sources_enabled", table_name="scrape_sources")
    op.drop_table("scrape_sources")


def downgrade() -> None:
    # 先建来源表，再补 scraped_videos.source_id 及 FK/索引
    op.create_table(
        "scrape_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("url", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "adapter", sa.String(length=30), nullable=False,
            server_default="ytdlp",
        ),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "interval_minutes", sa.Integer(), nullable=False,
            server_default="60",
        ),
        sa.Column("cursor", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False,
        ),
    )
    op.create_index(
        "ix_scrape_sources_enabled", "scrape_sources", ["enabled"],
        unique=False,
    )
    op.add_column(
        "scraped_videos",
        sa.Column("source_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_scraped_videos_source_id", "scraped_videos", ["source_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_scraped_videos_source_id", "scraped_videos", "scrape_sources",
        ["source_id"], ["id"], ondelete="SET NULL",
    )
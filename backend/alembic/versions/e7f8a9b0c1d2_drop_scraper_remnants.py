"""drop scrape_artifacts table and unused columns (videos.source_url, scraped_videos.description/tags)

Revision ID: e7f8a9b0c1d2
Revises: d4e5f6a7b8c9
Create Date: 2027-01-02

清理抓取模块的遗留产物：
- scrape_artifacts 表从未被任何代码读写（仅模型定义），直接删除
- videos.source_url 已无写入方（外部视频播放代理已移除）
- scraped_videos.description/tags 恒为空（抓取从不填充，仅标题可编辑）
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e7f8a9b0c1d2"
down_revision: Union[str, None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_scrape_artifacts_scraped_id", table_name="scrape_artifacts")
    op.drop_table("scrape_artifacts")
    op.drop_column("videos", "source_url")
    op.drop_column("scraped_videos", "description")
    op.drop_column("scraped_videos", "tags")


def downgrade() -> None:
    op.create_table(
        "scrape_artifacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "scraped_id", sa.Integer(), sa.ForeignKey(
                "scraped_videos.id", ondelete="CASCADE"
            ), nullable=False,
        ),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("uri", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("checksum", sa.String(length=128), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_scrape_artifacts_scraped_id", "scrape_artifacts", ["scraped_id"],
        unique=False,
    )
    op.add_column("videos", sa.Column("source_url", sa.Text(), nullable=True))
    op.add_column(
        "scraped_videos", sa.Column("description", sa.Text(), nullable=True)
    )
    op.add_column(
        "scraped_videos", sa.Column("tags", sa.String(length=500), nullable=True)
    )

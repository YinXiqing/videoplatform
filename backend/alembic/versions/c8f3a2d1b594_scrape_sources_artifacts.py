"""add scrape sources, canonical urls and artifacts

Revision ID: c8f3a2d1b594
Revises: b7d2e8f1a493
Create Date: 2026-12-28

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c8f3a2d1b594"
down_revision: Union[str, None] = "b7d2e8f1a493"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "scrape_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("url", sa.Text(), nullable=False, unique=True),
        sa.Column("adapter", sa.String(length=30), nullable=False, server_default="ytdlp"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("interval_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("cursor", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_scrape_sources_enabled", "scrape_sources", ["enabled"], unique=False)

    op.add_column("scraped_videos", sa.Column("source_id", sa.Integer(), nullable=True))
    op.add_column("scraped_videos", sa.Column("canonical_url", sa.Text(), nullable=True))
    op.create_index("ix_scraped_videos_source_id", "scraped_videos", ["source_id"], unique=False)
    op.create_index("ix_scraped_videos_canonical_url", "scraped_videos", ["canonical_url"], unique=False)
    op.create_index("uq_scraped_videos_canonical_url", "scraped_videos", ["canonical_url"], unique=True,
                    postgresql_where=sa.text("canonical_url IS NOT NULL"))
    op.create_foreign_key("fk_scraped_videos_source_id", "scraped_videos", "scrape_sources", ["source_id"], ["id"], ondelete="SET NULL")

    op.create_table(
        "scrape_artifacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scraped_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("uri", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("checksum", sa.String(length=128), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["scraped_id"], ["scraped_videos.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_scrape_artifacts_scraped_id", "scrape_artifacts", ["scraped_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_scrape_artifacts_scraped_id", table_name="scrape_artifacts")
    op.drop_table("scrape_artifacts")
    op.drop_constraint("fk_scraped_videos_source_id", "scraped_videos", type_="foreignkey")
    op.drop_index("uq_scraped_videos_canonical_url", table_name="scraped_videos")
    op.drop_index("ix_scraped_videos_canonical_url", table_name="scraped_videos")
    op.drop_index("ix_scraped_videos_source_id", table_name="scraped_videos")
    op.drop_column("scraped_videos", "canonical_url")
    op.drop_column("scraped_videos", "source_id")
    op.drop_index("ix_scrape_sources_enabled", table_name="scrape_sources")
    op.drop_table("scrape_sources")

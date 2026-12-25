"""add categories, comments, reports tables + video category_id + seed categories

Revision ID: c4e1a8d2f0b3
Revises: b0bcfcc3c918
Create Date: 2026-12-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c4e1a8d2f0b3'
down_revision: Union[str, None] = 'b0bcfcc3c918'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 初始分类种子数据（idempotent，存在即跳过）
SEED_CATEGORIES = [
    ("搞笑", "funny"), ("游戏", "gaming"), ("音乐", "music"),
    ("电影", "movie"), ("生活", "lifestyle"), ("科技", "tech"),
    ("体育", "sports"), ("知识", "knowledge"),
]


def upgrade() -> None:
    op.create_table(
        'categories',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(50), nullable=False),
        sa.Column('slug', sa.String(50), nullable=False),
        sa.Column('description', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_categories_name', 'categories', ['name'], unique=True)
    op.create_index('ix_categories_slug', 'categories', ['slug'], unique=True)

    op.add_column('videos', sa.Column('category_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_video_category', 'videos', 'categories', ['category_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_video_category_id', 'videos', ['category_id'])
    op.create_index('ix_video_status_view_count', 'videos', ['status', 'view_count'])

    op.create_table(
        'comments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('video_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_foreign_key('fk_comment_video', 'comments', 'videos', ['video_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('fk_comment_user', 'comments', 'users', ['user_id'], ['id'])
    op.create_foreign_key('fk_comment_parent', 'comments', 'comments', ['parent_id'], ['id'], ondelete='CASCADE')
    op.create_index('ix_comment_video_id', 'comments', ['video_id'])
    op.create_index('ix_comment_user_id', 'comments', ['user_id'])
    op.create_index('ix_comment_parent_id', 'comments', ['parent_id'])
    op.create_index('ix_comment_video_created', 'comments', ['video_id', 'created_at'])

    op.create_table(
        'reports',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('video_id', sa.Integer(), nullable=False),
        sa.Column('reporter_id', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(50), nullable=False),
        sa.Column('detail', sa.Text(), nullable=True),
        sa.Column('status', sa.String(20), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.Column('resolver_id', sa.Integer(), nullable=True),
    )
    op.create_foreign_key('fk_report_video', 'reports', 'videos', ['video_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('fk_report_reporter', 'reports', 'users', ['reporter_id'], ['id'])
    op.create_foreign_key('fk_report_resolver', 'reports', 'users', ['resolver_id'], ['id'])
    op.create_index('ix_report_video_id', 'reports', ['video_id'])
    op.create_index('ix_report_reporter_id', 'reports', ['reporter_id'])
    op.create_index('ix_report_status', 'reports', ['status'])

    for name, slug in SEED_CATEGORIES:
        op.execute(
            sa.text(
                "INSERT INTO categories (name, slug, created_at) "
                "SELECT :name, :slug, now() WHERE NOT EXISTS "
                "(SELECT 1 FROM categories WHERE slug = :slug)"
            ).bindparams(name=name, slug=slug)
        )


def downgrade() -> None:
    op.drop_table('reports')
    op.drop_table('comments')
    op.drop_index('ix_video_status_view_count', table_name='videos')
    op.drop_index('ix_video_category_id', table_name='videos')
    op.drop_constraint('fk_video_category', 'videos', type_='foreignkey')
    op.drop_column('videos', 'category_id')
    op.drop_table('categories')

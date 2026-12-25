"""分类：列表（含视频计数）、分类详情"""

from fastapi import APIRouter, Depends
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from app.deps import get_db
from app.models import Category, Video

router = APIRouter(tags=["video"])


@router.get("/categories")
async def list_categories(db: AsyncSession = Depends(get_db)):
    """全部分类 + 已审核视频数（按视频数倒序，用于侧栏导航）"""
    rows = (await db.execute(
        select(Category, func.count(Video.id).label("video_count"))
        .outerjoin(Video, and_(Video.category_id == Category.id, Video.status == "approved"))
        .group_by(Category.id)
        .order_by(func.count(Video.id).desc(), Category.id)
    )).all()
    return {
        "categories": [
            {**cat.to_dict(), "video_count": count} for cat, count in rows
        ]
    }


@router.get("/category/{slug}")
async def get_category(slug: str, db: AsyncSession = Depends(get_db)):
    """分类详情（供频道页 SEO 元数据用）"""
    cat = (await db.execute(select(Category).where(Category.slug == slug))).scalar_one_or_none()
    if not cat:
        from fastapi import HTTPException
        raise HTTPException(404, "分类不存在")
    return {"category": cat.to_dict()}

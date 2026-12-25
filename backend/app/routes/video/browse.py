"""视频浏览相关：列表、详情、搜索建议、我的视频 CRUD"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.deps import get_db, get_current_user, get_optional_user
from app.models import Video, User, Category
from app.routes.video.helpers import _delete_video, paginate

router = APIRouter(tags=["video"])


@router.get("/list")
async def list_videos(
    page: int = 1, per_page: int = Query(12, le=100), search: str = "", tag: str = "",
    category: str = "", sort: str = "newest", status: Optional[str] = None,
    orientation: Optional[str] = Query(None, pattern="^(landscape|portrait)$"),
    db: AsyncSession = Depends(get_db),
):
    q = select(Video).options(selectinload(Video.author_rel), selectinload(Video.category_rel))
    q = q.where(Video.status == status) if status else q.where(Video.status == "approved")
    if search:
        pat = f"%{search}%"
        q = q.join(User).where(or_(Video.title.ilike(pat), User.username.ilike(pat)))
    if tag:
        q = q.where(Video.tags.ilike(f"%{tag}%"))
    if category:
        q = q.join(Category).where(Category.slug == category)
    if orientation == "portrait":
        q = q.where(Video.height > Video.width)
    elif orientation == "landscape":
        q = q.where(Video.height <= Video.width)
    order = Video.view_count.desc() if sort == "popular" else Video.created_at.asc() if sort == "oldest" else Video.created_at.desc()
    items, total, pages = await paginate(db, q.order_by(order), page, per_page)
    return {"videos": [v.to_dict() for v in items], "total": total,
            "pages": pages, "current_page": page, "per_page": per_page}


@router.get("/hot")
async def hot_videos(window: str = Query("24h", pattern="^(24h|7d|30d)$"),
                     page: int = 1, per_page: int = Query(12, le=100),
                     db: AsyncSession = Depends(get_db)):
    """时间窗热榜（Redis 小时桶合并 Top）；无数据时回退按累计播放量排序。"""
    from app.counters import hot_video_ids
    hours = {"24h": 24, "7d": 168, "30d": 720}[window]
    ids = await hot_video_ids(hours, 500)

    if ids:
        page_ids = ids[(page - 1) * per_page: page * per_page]
        videos = (await db.execute(
            select(Video).options(selectinload(Video.author_rel), selectinload(Video.category_rel))
            .where(Video.id.in_(page_ids), Video.status == "approved")
        )).scalars().all()
        order = {vid: i for i, vid in enumerate(ids)}
        videos = sorted(videos, key=lambda v: order.get(v.id, 10**9))
        total = len(ids)
        return {"videos": [v.to_dict() for v in videos], "total": total,
                "pages": -(-total // per_page), "current_page": page,
                "window": window, "fallback": False}

    # 回退：按累计播放量（原 popular 逻辑）
    q = (select(Video).options(selectinload(Video.author_rel), selectinload(Video.category_rel))
         .where(Video.status == "approved")
         .order_by(Video.view_count.desc(), Video.created_at.desc()))
    items, total, pages = await paginate(db, q, page, per_page)
    return {"videos": [v.to_dict() for v in items], "total": total,
            "pages": pages, "current_page": page, "window": window, "fallback": True}


@router.get("/suggest")
async def suggest_videos(q: str = "", limit: int = Query(5, le=10), db: AsyncSession = Depends(get_db)):
    """搜索建议：返回匹配的视频标题"""
    if not q.strip():
        return {"suggestions": []}
    pat = f"%{q}%"
    items = (await db.execute(
        select(Video.title).where(Video.status == "approved", Video.title.ilike(pat))
        .distinct().limit(limit)
    )).scalars().all()
    return {"suggestions": items}


@router.get("/detail/{video_id}")
async def get_video_detail(video_id: int, db: AsyncSession = Depends(get_db),
                           user: Optional[User] = Depends(get_optional_user)):
    video = await db.get(Video, video_id, options=[selectinload(Video.author_rel), selectinload(Video.category_rel)])
    if not video:
        raise HTTPException(404, "视频不存在")
    if video.status != "approved":
        if not user or (user.id != video.user_id and user.role != "admin"):
            raise HTTPException(404, "视频不存在")
    return {"video": video.to_dict()}


@router.get("/my-videos")
async def get_my_videos(page: int = 1, per_page: int = Query(10, le=100),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    q = (select(Video).options(selectinload(Video.author_rel), selectinload(Video.category_rel))
         .where(Video.user_id == user.id).order_by(Video.created_at.desc()))
    items, total, pages = await paginate(db, q, page, per_page)
    return {"videos": [v.to_dict() for v in items], "total": total,
            "pages": pages, "current_page": page, "per_page": per_page}


class VideoUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[str | list] = None
    category: Optional[str] = None  # slug 或空串（清空分类）


@router.put("/my-videos/{video_id}/edit")
async def update_user_video(video_id: int, data: VideoUpdate,
                            db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video or video.user_id != user.id:
        raise HTTPException(403, "访问被拒绝")
    if data.title:
        if len(data.title) > 255:
            raise HTTPException(400, "title max length is 255")
        video.title = data.title
    if data.description is not None:
        if len(data.description) > 5000:
            raise HTTPException(400, "description max length is 5000")
        video.description = data.description
    if data.tags is not None:
        video.tags = ",".join(data.tags) if isinstance(data.tags, list) else data.tags
    if data.category is not None:
        if data.category == "":
            video.category_id = None
        else:
            cat = (await db.execute(
                select(Category).where(Category.slug == data.category)
            )).scalar_one_or_none()
            if not cat:
                raise HTTPException(400, "分类不存在")
            video.category_id = cat.id
    await db.commit()
    await db.refresh(video)
    return {"message": "Video updated successfully", "video": video.to_dict()}


@router.delete("/my-videos/{video_id}/delete")
async def delete_user_video(video_id: int, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video or video.user_id != user.id:
        raise HTTPException(403, "访问被拒绝")
    await _delete_video(db, video)
    await db.commit()
    return {"message": "Video deleted successfully"}

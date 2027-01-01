"""收藏、历史记录、播放进度"""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy import asc, desc, select, delete as sa_delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.deps import get_db, get_current_user
from app.models import Video, WatchHistory, Favorite, User
from app.routes.video.helpers import paginate

router = APIRouter(tags=["video"])


class BatchHistoryDelete(BaseModel):
    video_ids: list[PositiveInt] = Field(min_length=1, max_length=100)


@router.post("/history/batch-delete")
async def remove_history_entries(data: BatchHistoryDelete,
                                 db: AsyncSession = Depends(get_db),
                                 user: User = Depends(get_current_user)):
    result = await db.execute(sa_delete(WatchHistory).where(
        WatchHistory.user_id == user.id,
        WatchHistory.video_id.in_(set(data.video_ids)),
    ))
    await db.commit()
    return {"deleted_count": result.rowcount or 0}


@router.post("/history/{video_id}", status_code=200)
async def record_history(video_id: int, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video or video.status != "approved":
        return {"ok": False}
    existing = (await db.execute(
        select(WatchHistory).where(WatchHistory.user_id == user.id, WatchHistory.video_id == video_id)
    )).scalar_one_or_none()
    if existing:
        existing.watched_at = datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        db.add(WatchHistory(user_id=user.id, video_id=video_id))
    await db.commit()
    return {"ok": True}


class ProgressUpdate(BaseModel):
    progress_seconds: float


@router.post("/progress/{video_id}")
async def save_progress(video_id: int, data: ProgressUpdate,
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """上报播放进度（upsert）。接近结尾（剩余 ≤10s）视为看完，进度归零。"""
    video = await db.get(Video, video_id)
    if not video or video.status != "approved":
        raise HTTPException(404, "视频不存在")
    p = max(0.0, float(data.progress_seconds))
    if video.duration and p >= video.duration - 10:
        p = 0.0
    existing = (await db.execute(
        select(WatchHistory).where(WatchHistory.user_id == user.id, WatchHistory.video_id == video_id)
    )).scalar_one_or_none()
    if existing:
        existing.progress_seconds = int(p)
        existing.watched_at = datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        db.add(WatchHistory(user_id=user.id, video_id=video_id, progress_seconds=int(p)))
    await db.commit()
    return {"ok": True, "progress_seconds": int(p)}


@router.get("/progress/{video_id}")
async def get_progress(video_id: int, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_current_user)):
    existing = (await db.execute(
        select(WatchHistory).where(WatchHistory.user_id == user.id, WatchHistory.video_id == video_id)
    )).scalar_one_or_none()
    return {"progress_seconds": existing.progress_seconds if existing else 0}


@router.get("/history")
async def get_history(page: int = 1, per_page: int = Query(20, le=100),
                      unfinished: bool = False,
                      sort_by: str = Query("watched_at", pattern="^(watched_at|progress_seconds)$"),
                      sort_order: str = Query("desc", pattern="^(asc|desc)$"),
                      start_at: datetime | None = None,
                      end_before: datetime | None = None,
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    q = (select(WatchHistory)
         .options(selectinload(WatchHistory.video).selectinload(Video.author_rel),
         selectinload(WatchHistory.video).selectinload(Video.category_rel))
         .where(WatchHistory.user_id == user.id))
    start_bound = (
        start_at.astimezone(timezone.utc).replace(tzinfo=None)
        if start_at and start_at.tzinfo
        else start_at
    )
    end_bound = (
        end_before.astimezone(timezone.utc).replace(tzinfo=None)
        if end_before and end_before.tzinfo
        else end_before
    )
    if start_bound and end_bound and start_bound >= end_bound:
        raise HTTPException(422, "开始时间必须早于结束时间")
    if start_bound:
        q = q.where(WatchHistory.watched_at >= start_bound)
    if end_bound:
        q = q.where(WatchHistory.watched_at < end_bound)
    if unfinished:
        q = q.where(WatchHistory.progress_seconds > 0)
    sort_column = (
        WatchHistory.progress_seconds
        if sort_by == "progress_seconds"
        else WatchHistory.watched_at
    )
    sort_expression = desc(sort_column) if sort_order == "desc" else asc(sort_column)
    if sort_by == "progress_seconds":
        q = q.order_by(sort_expression, WatchHistory.watched_at.desc(), WatchHistory.id.desc())
    else:
        q = q.order_by(sort_expression, WatchHistory.id.desc())
    items, total, pages = await paginate(db, q, page, per_page)
    return {
        "history": [{"watched_at": h.watched_at.isoformat(), "video": h.video.to_dict(),
                     "progress_seconds": h.progress_seconds}
                    for h in items if h.video],
        "total": total, "pages": pages, "current_page": page,
    }


@router.delete("/history")
async def clear_history(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await db.execute(sa_delete(WatchHistory).where(WatchHistory.user_id == user.id))
    await db.commit()
    return {"message": "History cleared"}


@router.delete("/history/{video_id}")
async def remove_history_entry(video_id: int, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_current_user)):
    await db.execute(sa_delete(WatchHistory).where(
        WatchHistory.user_id == user.id, WatchHistory.video_id == video_id
    ))
    await db.commit()
    return {"ok": True}


@router.post("/favorite/{video_id}")
async def toggle_favorite(video_id: int, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video or video.status != "approved":
        raise HTTPException(404, "视频不存在")
    existing = (await db.execute(
        select(Favorite).where(Favorite.user_id == user.id, Favorite.video_id == video_id)
    )).scalar_one_or_none()
    if existing:
        await db.delete(existing)
        await db.commit()
        return {"favorited": False}
    db.add(Favorite(user_id=user.id, video_id=video_id))
    await db.commit()
    return {"favorited": True}


@router.get("/favorites")
async def get_favorites(page: int = 1, per_page: int = Query(20, le=100),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    q = (select(Favorite)
         .options(selectinload(Favorite.video).selectinload(Video.author_rel),
         selectinload(Favorite.video).selectinload(Video.category_rel))
         .where(Favorite.user_id == user.id)
         .order_by(Favorite.created_at.desc()))
    items, total, pages = await paginate(db, q, page, per_page)
    return {
        "favorites": [{"created_at": h.created_at.isoformat(), "video": h.video.to_dict()}
                      for h in items if h.video],
        "total": total, "pages": pages, "current_page": page,
    }


@router.get("/favorited/{video_id}")
async def check_favorited(video_id: int, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_user)):
    existing = (await db.execute(
        select(Favorite).where(Favorite.user_id == user.id, Favorite.video_id == video_id)
    )).scalar_one_or_none()
    return {"favorited": existing is not None}



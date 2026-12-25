"""举报：用户提交举报，管理员处理"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.deps import get_db, get_current_user
from app.models import Video, User, Report
from app.routes.video.helpers import paginate
from app.limiter import limiter

router = APIRouter(tags=["video"])

REASONS = {"违法内容", "侵权", "色情低俗", "暴力血腥", "垃圾广告", "其他"}


class ReportCreate(BaseModel):
    reason: str
    detail: str = ""


@router.post("/report/{video_id}", status_code=201)
@limiter.limit("5/minute")  # 防举报刷单
async def report_video(request: Request, video_id: int, data: ReportCreate,
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(404, "视频不存在")
    if data.reason not in REASONS:
        raise HTTPException(400, "无效的举报类型")
    if len(data.detail) > 1000:
        raise HTTPException(400, "举报说明最多 1000 字")

    # 同一用户对同一视频只保留一条未处理举报
    existing = (await db.execute(
        select(Report).where(
            Report.video_id == video_id, Report.reporter_id == user.id,
            Report.status == "pending",
        )
    )).scalar_one_or_none()
    if existing:
        return {"message": "已举报过该视频，管理员会尽快处理", "report_id": existing.id}

    report = Report(video_id=video_id, reporter_id=user.id,
                    reason=data.reason, detail=data.detail.strip())
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return {"message": "举报已提交", "report_id": report.id}


@router.get("/report/mine")
async def my_reports(page: int = 1, per_page: int = Query(20, le=100),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """当前用户提交的举报列表（含处理状态，闭环反馈）"""
    q = (select(Report)
         .options(selectinload(Report.video_rel))
         .where(Report.reporter_id == user.id)
         .order_by(Report.created_at.desc()))
    items, total, pages = await paginate(db, q, page, per_page)
    return {"reports": [r.to_dict() for r in items], "total": total,
            "pages": pages, "current_page": page}

"""管理员：举报处理（含下架视频）"""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.deps import get_db, require_admin
from app.models import Report, Video, User
from app.routes.video.helpers import paginate

router = APIRouter(tags=["admin"])


@router.get("/reports")
async def list_reports(status: str = Query("pending", pattern="^(pending|resolved|dismissed)$"),
                       page: int = 1, per_page: int = Query(20, le=100),
                       db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    q = (select(Report)
         .options(selectinload(Report.video_rel), selectinload(Report.reporter_rel))
         .where(Report.status == status)
         .order_by(Report.created_at.asc()))
    items, total, pages = await paginate(db, q, page, per_page)
    return {"reports": [r.to_dict() for r in items], "total": total,
            "pages": pages, "current_page": page, "status_filter": status}


class ReportAction(BaseModel):
    action: str  # resolve: 标记已处理 / dismiss: 驳回 / take_down: 下架视频并标记已处理


@router.patch("/reports/{report_id}")
async def handle_report(report_id: int, data: ReportAction,
                        db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "举报不存在")
    if report.status != "pending":
        raise HTTPException(400, "该举报已处理")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if data.action == "take_down":
        video = await db.get(Video, report.video_id)
        if video:
            video.status = "rejected"
            # 快速下架：立即删除原片/封面/HLS，释放磁盘
            from app.routes.video.helpers import _delete_video_files
            await _delete_video_files(video)
        # 感知哈希指纹进黑名单：相同内容的再上传将被自动拦截
        from app.fingerprints import ban_fingerprints
        await ban_fingerprints(db, report.video_id)
        # 同视频的其他待处理举报一并结清（举报闭环）
        await db.execute(
            update(Report)
            .where(Report.video_id == report.video_id,
                   Report.status == "pending",
                   Report.id != report.id)
            .values(status="resolved", resolved_at=now, resolver_id=admin.id)
        )
        report.status = "resolved"
    elif data.action == "resolve":
        report.status = "resolved"
    elif data.action == "dismiss":
        report.status = "dismissed"
    else:
        raise HTTPException(400, "无效的操作")
    report.resolved_at = now
    report.resolver_id = admin.id
    await db.commit()
    return {"message": "举报已处理", "report_id": report.id, "status": report.status}

"""视频播放、流媒体、HLS、封面、下载"""

import re
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
import aiohttp
from app.deps import get_db, get_current_user, get_optional_user
from app.models import Video, WatchHistory, User
from config import settings
from app.routes.video.helpers import (
    _ip_view_cache, _get_session, _cache_remote_cover,
    _validate_public_http_url,
)
from app.logger import logger

router = APIRouter(tags=["video"])


def _client_ip(request: Request) -> str:
    """客户端 IP：仅在 TRUST_PROXY（部署在 nginx 后）时信任 X-Forwarded-For，
    直连场景防止客户端伪造 XFF 绕过 IP 维度去重/限流。"""
    if settings.TRUST_PROXY:
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _can_access_video(video: Video, user: Optional[User]) -> bool:
    return video.status == "approved" or (
        user is not None and (user.id == video.user_id or user.role == "admin")
    )


def _media_cache_control(video: Video, max_age: int) -> str:
    if video.status == "approved":
        return f"public, max-age={max_age}"
    return "private, no-store"


@router.get("/stream/{video_id}")
async def stream_video(request: Request, video_id: int, response: Response,
                       db: AsyncSession = Depends(get_db),
                       user: Optional[User] = Depends(get_optional_user)):
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(404)
    if not _can_access_video(video, user):
        raise HTTPException(403, "访问被拒绝")
    if video.status != "approved":
        response.headers["Cache-Control"] = "private, no-store"
    import time as _time
    should_count = True
    if user:
        recent = (await db.execute(
            select(WatchHistory).where(
                WatchHistory.user_id == user.id,
                WatchHistory.video_id == video_id,
                WatchHistory.watched_at >= datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1),
            )
        )).scalars().first()
        if recent:
            should_count = False
    else:
        ip = _client_ip(request)
        key = (ip, video_id)
        if key in _ip_view_cache:
            should_count = False
        else:
            _ip_view_cache[key] = True
    if should_count:
        from app.counters import record_view
        if not await record_view(video_id):
            # Redis 不可用回退直写 PG（保持原行为）
            await db.execute(update(Video).where(Video.id == video_id).values(view_count=Video.view_count + 1))
            await db.commit()
    if video.hls_ready:
        return {"is_hls": True, "video_url": f"/api/video/hls/{video_id}/index.m3u8"}
    path = settings.UPLOAD_FOLDER / video.filename
    if path.exists():
        return {"is_hls": False, "video_url": f"/api/video/file/{video_id}"}
    raise HTTPException(503, "视频正在处理中，请稍后再试")


@router.get("/file/{video_id}")
async def serve_file(video_id: int, db: AsyncSession = Depends(get_db),
                     user: Optional[User] = Depends(get_optional_user)):
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(404)
    if not _can_access_video(video, user):
        raise HTTPException(403)
    path = settings.UPLOAD_FOLDER / video.filename
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="video/mp4",
                        headers={"Cache-Control": _media_cache_control(video, 86400)})


@router.get("/hls/{video_id}/{filename}")
async def serve_hls(video_id: int, filename: str, db: AsyncSession = Depends(get_db),
                    user: Optional[User] = Depends(get_optional_user)):
    video = await db.get(Video, video_id)
    if not video or not video.hls_ready:
        raise HTTPException(404)
    if not _can_access_video(video, user):
        raise HTTPException(403)
    path = settings.UPLOAD_FOLDER / "hls" / str(video_id) / filename
    if not path.exists():
        raise HTTPException(404)
    ct = "application/vnd.apple.mpegurl" if filename.endswith(".m3u8") else "video/mp2t"
    return FileResponse(path, media_type=ct,
                        headers={
                            "Cache-Control": (
                                "public, max-age=31536000, immutable"
                                if video.status == "approved"
                                else "private, no-store"
                            )
                        })


@router.get("/cover/{video_id}")
async def get_cover(video_id: int, db: AsyncSession = Depends(get_db),
                    user: Optional[User] = Depends(get_optional_user)):
    video = await db.get(Video, video_id)
    if not video or not video.cover_image:
        raise HTTPException(404)
    if not _can_access_video(video, user):
        raise HTTPException(404)
    if video.cover_image.startswith("http"):
        # 远程封面回源前先做 SSRF 校验（cover_url 在抓取阶段也会校验，
        # 这里兜底防御页面内容被替换/历史脏数据）
        ok, _reason = await _validate_public_http_url(video.cover_image)
        if not ok:
            logger.warning("cover_url_blocked", video_id=video.id,
                           cover_url=video.cover_image[:200])
            raise HTTPException(404)
        local = await _cache_remote_cover(video.cover_image, video.page_url or video.cover_image)
        if not local.startswith("http"):
            return FileResponse(settings.UPLOAD_FOLDER / local,
                                headers={
                                    "Cache-Control": _media_cache_control(video, 86400)
                                })
        async def _gen():
            try:
                referer = video.page_url or video.cover_image
                async with _get_session().get(video.cover_image,
                                     headers={"User-Agent": "Mozilla/5.0", "Referer": referer},
                                     ssl=False, timeout=aiohttp.ClientTimeout(total=10)) as r:
                        if r.status >= 400:
                            return
                        async for chunk in r.content.iter_chunked(8192):
                            yield chunk
            except Exception as e:
                logger.warning("cover_stream_failed", video_id=video_id, error=str(e))
                return
        ct = "image/jpeg"
        if video.cover_image.split("?")[0].endswith(".png"):
            ct = "image/png"
        elif video.cover_image.split("?")[0].endswith(".webp"):
            ct = "image/webp"
        headers = (
            {}
            if video.status == "approved"
            else {"Cache-Control": "private, no-store"}
        )
        return StreamingResponse(_gen(), media_type=ct, headers=headers)
    path = settings.UPLOAD_FOLDER / video.cover_image
    if not path.exists():
        # 封面文件缺失（上传时抽取失败、文件被清理等）：退回用视频首帧生成封面，
        # 避免列表/详情显示空白占位
        from app.routes.video.helpers import _extract_cover
        source = settings.UPLOAD_FOLDER / video.filename
        if not source.is_file():
            raise HTTPException(404)
        fallback = f"cover_{video.id}_fallback.jpg"
        if not await _extract_cover(source, fallback):
            raise HTTPException(404)
        path = settings.UPLOAD_FOLDER / fallback
    return FileResponse(
        path, headers={"Cache-Control": _media_cache_control(video, 86400)}
    )


@router.get("/download/{video_id}")
async def download_video(video_id: int, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video:
        raise HTTPException(404)
    if not _can_access_video(video, user):
        raise HTTPException(403)
    path = settings.UPLOAD_FOLDER / video.filename
    if not path.exists():
        raise HTTPException(404)
    safe_title = re.sub(r'[\\/:*?"<>|]', '', video.title).strip() or f'video_{video_id}'
    filename = f"{safe_title}.mp4"
    from urllib.parse import quote
    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return FileResponse(path, media_type="video/mp4",
                        headers={"Content-Disposition": disposition,
                                 "Cache-Control": _media_cache_control(video, 86400)})

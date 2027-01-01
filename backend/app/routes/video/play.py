"""视频播放、流媒体、HLS、封面、下载、代理"""

import re, asyncio, json
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Query, Response
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
import aiohttp
from app.deps import get_db, get_current_user, get_optional_user
from app.models import Video, WatchHistory, User, ScrapedVideoInfo
from config import settings
from app.limiter import limiter
from app.routes.video.helpers import (
    _ip_view_cache, BLOCKED, _get_session,
    _is_private_ip, _resolve_public_only, _is_allowed_proxy_host,
    _get_allowed_hosts, _segment_hosts, _cache_remote_cover,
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


@router.get("/proxy")
@limiter.limit("60/minute")
async def proxy_stream(request: Request, url: str, referer: str = "",
                       db: AsyncSession = Depends(get_db)):
    from urllib.parse import urlparse, urljoin, urlunparse, quote
    try:
        p = urlparse(url)
        if not p.hostname or p.scheme not in ("http", "https"):
            raise HTTPException(403, "已阻止")
        host = p.hostname.lower().rstrip(".")
        if BLOCKED.match(host) or _is_private_ip(host):
            raise HTTPException(403, "已阻止")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "无效的 URL")

    # DNS 解析后逐一校验 IP（防 DNS 重绑定指向内网）
    if not await _resolve_public_only(host):
        raise HTTPException(403, "已阻止")
    # 域名白名单：只允许代理 DB 中抓取源域名（及其子域名、清单内引用的分段域名）
    await _get_allowed_hosts(db)
    if not _is_allowed_proxy_host(host):
        raise HTTPException(403, "已阻止")

    stored_headers: dict = {}
    try:
        # 请求头来自抓取清单（Video.source_url 已无写入方）
        info = (await db.execute(
            select(ScrapedVideoInfo).where(ScrapedVideoInfo.source_url == url)
        )).scalars().first()
        if info and info.http_headers:
            parsed = json.loads(info.http_headers)
            if isinstance(parsed, dict):
                stored_headers = parsed
    except Exception as e:
        logger.warning("proxy_headers_parse_failed", url=url[:120], error=str(e))

    effective_referer = referer or stored_headers.get("Referer") or f"{p.scheme}://{p.netloc}/"
    user_agent = stored_headers.get("User-Agent") or \
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
    req_headers = {**stored_headers, "Referer": effective_referer, "User-Agent": user_agent, "Origin": f"{p.scheme}://{p.netloc}"}

    async def _gen():
        try:
            async with _get_session().get(url, headers=req_headers, ssl=False) as r:
                    if r.status >= 400:
                        return
                    ct = r.headers.get("Content-Type", "")
                    if "m3u8" in ct or ".m3u8" in url:
                        text = await r.text()
                        base = urlunparse((p.scheme, p.netloc, p.path, "", "", "")).rsplit("/", 1)[0] + "/"
                        lines = []
                        for l in text.splitlines():
                            stripped = l.strip()
                            if stripped and not stripped.startswith("#"):
                                seg_url = urljoin(base, stripped)
                                # 把分段域名加入放行缓存（CDN 域名可能与清单域名不同）
                                try:
                                    seg_host = urlparse(seg_url).hostname
                                    if seg_host:
                                        _segment_hosts[seg_host.lower().rstrip(".")] = True
                                except Exception:
                                    pass
                                lines.append(
                                    f"/api/video/proxy?url={quote(seg_url, safe='')}"
                                    f"&referer={quote(effective_referer, safe='')}")
                            else:
                                lines.append(l)
                        yield "\n".join(lines).encode()
                    else:
                        async for chunk in r.content.iter_chunked(8192):
                            yield chunk
        except Exception as e:
            logger.warning("proxy_stream_failed", url=url[:120], error=str(e))
            return

    ct = "application/vnd.apple.mpegurl" if ".m3u8" in url else "application/octet-stream"
    return StreamingResponse(_gen(), media_type=ct, headers={"Access-Control-Allow-Origin": "*"})

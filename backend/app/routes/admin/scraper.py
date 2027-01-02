"""管理后台：抓取、下载、导入、代理"""

import uuid, asyncio, json, shutil, time
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional
from app.routes.video.helpers import (
    _get_session, paginate, _ydlp_extract, _ydlp_discover,
    _extract_91pn, _is_91pn_url, _extract_hsex, _is_hsex_url, _yt_dlp_proxy,
    _validate_public_http_url, _fetch_public_bytes,
    ScraperEgressPolicyError, _require_scraper_egress_proxy,
)
from app.routes.admin.scrape_adapters import canonicalize_url
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, FileResponse
from pydantic import BaseModel
from sqlalchemy import select, update, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
import aiohttp, aiofiles
from app.deps import get_db, require_admin
from app.models import User, Video, ScrapedVideoInfo, ScrapeAttempt
from app.logger import logger
from app.storage import (
    StorageQuotaExceeded,
    release_storage_reservation,
    reserve_storage,
)
from config import settings

router = APIRouter(tags=["admin"])


# ── 抓取 ──

SCRAPE_FORMAT = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
SCRAPE_EXTRACTOR_ARGS = {"youtube": {"skip": ["dash"]}}


class ScrapeDownloadTooLarge(RuntimeError):
    pass


def _track_download_size(
    downloaded_by_format: dict[str, int],
    format_key: str,
    downloaded_bytes: int,
    max_bytes: int,
) -> int:
    downloaded_by_format[format_key] = max(
        downloaded_by_format.get(format_key, 0), downloaded_bytes
    )
    total_downloaded = sum(downloaded_by_format.values())
    if total_downloaded > max_bytes:
        raise ScrapeDownloadTooLarge("下载超过允许的最大文件大小")
    return total_downloaded


def _friendly_scrape_error(e: Exception) -> str:
    """把 yt-dlp 的原始异常转成面向用户的中文提示（保留原始信息供排查）。"""
    msg = str(e)
    low = msg.lower()
    if "scraper_egress_proxy" in low:
        return msg
    if "cloudflare" in low or ("403" in msg and ("anti" in low or "bot" in low)):
        return "该网站启用了反爬保护（如 Cloudflare 人机验证），本工具不支持绕过，请更换视频来源"
    if "403" in msg:
        return "目标网站拒绝了访问（403），该资源可能仅限站内访问，无法获取"
    if "404" in msg:
        return "页面不存在或已被删除（404），请检查 URL 是否正确"
    if "unsupported url" in low:
        return "无法识别该页面中的视频资源，请确认是视频页面或直链"
    if "timed out" in low or "timeout" in low:
        return "请求超时，请检查网络或稍后重试"
    return f"抓取失败: {msg[:300]}"


async def _download_cover(scraped_id: int, cover_url: str, source_url: str) -> str | None:
    if not cover_url or not cover_url.startswith("http"):
        return None
    reservation_token = None
    try:
        reservation_token = await asyncio.to_thread(
            reserve_storage, 10 * 1024 * 1024
        )
        ext = cover_url.split("?")[0].rsplit(".", 1)[-1].lower()
        if ext not in ("jpg", "jpeg", "png", "webp"):
            ext = "jpg"
        fname = f"cover_{scraped_id}.{ext}"
        content, content_type, _ = await _fetch_public_bytes(
            cover_url,
            max_bytes=10 * 1024 * 1024,
            max_redirects=5,
            headers={"Referer": source_url or cover_url},
        )
        if not content_type.startswith("image/"):
            logger.warning("download_cover_bad_content_type",
                           scraped_id=scraped_id, content_type=content_type)
            return None
        async with aiofiles.open(settings.UPLOAD_FOLDER / fname, "wb") as f:
            await f.write(content)
        return fname
    except Exception as e:
        logger.warning("download_cover_failed", scraped_id=scraped_id, error=str(e))
        return None
    finally:
        if reservation_token:
            try:
                await asyncio.to_thread(
                    release_storage_reservation, reservation_token
                )
            except Exception as e:
                logger.warning(
                    "scrape_cover_reservation_release_failed",
                    scraped_id=scraped_id,
                    reservation=reservation_token,
                    error=str(e),
                )


class ScrapeIn(BaseModel):
    url: str


class DiscoverIn(BaseModel):
    url: str
    limit: int = 50


@router.post("/scrape/discover")
async def discover_scrape_list(data: DiscoverIn, _: User = Depends(require_admin)):
    url = data.url.strip()
    ok, reason = await _validate_public_http_url(url)
    if not ok:
        raise HTTPException(400, reason)

    loop = asyncio.get_running_loop()
    try:
        title, entries = await loop.run_in_executor(None, _ydlp_discover, url, data.limit)
    except ScraperEgressPolicyError as e:
        raise HTTPException(503, str(e)) from e
    except Exception as e:
        raise HTTPException(500, _friendly_scrape_error(e))

    safe_entries = []
    for entry in entries:
        entry_url = entry.get("url", "")
        ok, _ = await _validate_public_http_url(entry_url)
        if ok:
            safe_entries.append(entry)
    return {"title": title, "entries": safe_entries, "count": len(safe_entries)}


@router.post("/scrape")
async def scrape_video(data: ScrapeIn, db: AsyncSession = Depends(get_db),
                       admin: User = Depends(require_admin)):
    url = data.url.strip()
    ok, reason = await _validate_public_http_url(url)
    if not ok:
        raise HTTPException(400, reason)
    canonical_url = canonicalize_url(url)
    existing = (await db.execute(select(ScrapedVideoInfo).where(
        (ScrapedVideoInfo.canonical_url == canonical_url) |
        ((ScrapedVideoInfo.canonical_url.is_(None)) & (ScrapedVideoInfo.source_url == url))
    ))).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "该 URL 已抓取过")
    loop = asyncio.get_running_loop()
    try:
        if not _is_91pn_url(url):
            _require_scraper_egress_proxy()
        if _is_91pn_url(url):
            title, cover_url, duration, video_url, http_headers, is_m3u8, resolution = await loop.run_in_executor(
                None, _extract_91pn, url)
        elif _is_hsex_url(url):
            title, cover_url, duration, video_url, http_headers, is_m3u8, resolution = await loop.run_in_executor(
                None, _extract_hsex, url)
        else:
            title, cover_url, duration, video_url, http_headers, is_m3u8, resolution = await loop.run_in_executor(
                None, _ydlp_extract, url, SCRAPE_FORMAT, SCRAPE_EXTRACTOR_ARGS)
    except ScraperEgressPolicyError as e:
        raise HTTPException(503, str(e)) from e
    except Exception as e:
        raise HTTPException(500, _friendly_scrape_error(e))

    media_ok, media_reason = await _validate_public_http_url(video_url)
    if not media_ok:
        raise HTTPException(400, f"抓取到的视频地址不安全: {media_reason}")

    scraped = ScrapedVideoInfo(source_url=url, title=title, description="",
                               video_url=video_url, cover_url=cover_url, duration=duration,
                               tags="", http_headers=json.dumps(http_headers) if http_headers else None,
                               is_m3u8=is_m3u8, resolution=resolution,
                               canonical_url=canonical_url)
    db.add(scraped)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        existing = (await db.execute(select(ScrapedVideoInfo.id).where(
            ScrapedVideoInfo.canonical_url == canonical_url
        ))).scalar_one_or_none()
        if existing:
            raise HTTPException(409, "该 URL 已抓取过") from e
        raise
    await db.refresh(scraped)

    return {"message": "视频信息抓取成功",
            "scraped_info": {"source_url": url, "title": title, "description": "",
                             "video_url": video_url, "cover_url": cover_url, "tags": "",
                             "resolution": resolution},
            "scraped_id": scraped.id}


class BatchScrapeIn(BaseModel):
    urls: list[str]


@router.post("/scrape/batch")
async def scrape_videos_batch(data: BatchScrapeIn, db: AsyncSession = Depends(get_db),
                              admin: User = Depends(require_admin)):
    urls = []
    canonical_by_url = {}
    seen_canonical = set()
    for raw_url in data.urls:
        url = raw_url.strip()
        if not url:
            continue
        try:
            canonical_url = canonicalize_url(url)
        except ValueError:
            canonical_url = url
        if canonical_url in seen_canonical:
            continue
        seen_canonical.add(canonical_url)
        urls.append(url)
        canonical_by_url[url] = canonical_url
        if len(urls) == 50:
            break
    if not urls:
        raise HTTPException(400, "没有提供有效的 URL")
    # SSRF 防护：先剔除非法/内网 URL，逐条给出原因，不阻塞其余合法 URL
    invalid_details = []
    valid_urls = []
    for u in urls:
        ok, reason = await _validate_public_http_url(u)
        if ok:
            valid_urls.append(u)
        else:
            invalid_details.append({"url": u[:200], "reason": reason})
    if any(not _is_91pn_url(url) for url in valid_urls):
        try:
            _require_scraper_egress_proxy()
        except ScraperEgressPolicyError as e:
            raise HTTPException(503, str(e)) from e
    candidate_canonicals = [canonical_by_url[url] for url in valid_urls]
    existing_canonicals = set((await db.execute(
        select(ScrapedVideoInfo.canonical_url).where(
            ScrapedVideoInfo.canonical_url.in_(candidate_canonicals)
        )
    )).scalars().all())
    existing_sources = set((await db.execute(
        select(ScrapedVideoInfo.source_url).where(
            ScrapedVideoInfo.source_url.in_(valid_urls)
        )
    )).scalars().all())
    duplicate_urls = [
        url for url in valid_urls
        if canonical_by_url[url] in existing_canonicals or url in existing_sources
    ]
    urls = [
        url for url in valid_urls
        if canonical_by_url[url] not in existing_canonicals and url not in existing_sources
    ]
    if not urls and not invalid_details:
        raise HTTPException(409, "所有 URL 均已抓取过")
    loop = asyncio.get_running_loop()
    sem = asyncio.Semaphore(3)

    async def scrape_one(url: str):
        async with sem:
            try:
                if not _is_91pn_url(url):
                    _require_scraper_egress_proxy()
                if _is_91pn_url(url):
                    title, cover_url, duration, video_url, http_headers, is_m3u8, resolution = await loop.run_in_executor(
                        None, _extract_91pn, url)
                elif _is_hsex_url(url):
                    title, cover_url, duration, video_url, http_headers, is_m3u8, resolution = await loop.run_in_executor(
                        None, _extract_hsex, url)
                else:
                    title, cover_url, duration, video_url, http_headers, is_m3u8, resolution = await loop.run_in_executor(
                        None, _ydlp_extract, url, SCRAPE_FORMAT, SCRAPE_EXTRACTOR_ARGS)
                media_ok, media_reason = await _validate_public_http_url(video_url)
                if not media_ok:
                    return None, f"抓取到的视频地址不安全: {media_reason}"
                return ScrapedVideoInfo(source_url=url, title=title, description="",
                                        video_url=video_url, cover_url=cover_url, duration=duration, tags="",
                                        http_headers=json.dumps(http_headers) if http_headers else None,
                                        is_m3u8=is_m3u8, resolution=resolution,
                                        canonical_url=canonical_by_url[url]), None
            except Exception as e:
                logger.warning("batch_scrape_one_failed", url=url[:120], error=str(e))
                return None, _friendly_scrape_error(e)

    results = await asyncio.gather(*[scrape_one(u) for u in urls])
    success = 0
    failed_details = list(invalid_details)
    failed_details.extend(
        {"url": url[:200], "reason": "该 URL 已抓取过"}
        for url in duplicate_urls
    )
    for (item, err), u in zip(results, urls):
        if item:
            try:
                async with db.begin_nested():
                    db.add(item)
                    await db.flush()
                success += 1
            except IntegrityError:
                existing = (await db.execute(select(ScrapedVideoInfo.id).where(
                    ScrapedVideoInfo.canonical_url == item.canonical_url
                ))).scalar_one_or_none()
                if existing:
                    failed_details.append({
                        "url": u[:200],
                        "reason": "该 URL 已被其他请求抓取",
                    })
                else:
                    raise
        else:
            failed_details.append({"url": u[:200], "reason": err})
    await db.commit()
    failed = len(urls) - success + len(invalid_details) + len(duplicate_urls)
    return {"message": f"批量抓取完成：成功 {success} 个，失败 {failed} 个",
            "success": success, "failed": failed, "failed_details": failed_details}


@router.get("/scraped")
async def get_scraped_videos(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    status: str = Query("pending", pattern="^(all|pending|published)$"),
    download_status: Optional[str] = Query(
        None, pattern="^(none|downloading|done|failed)$"
    ),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = select(ScrapedVideoInfo)
    if status != "all":
        q = q.where(ScrapedVideoInfo.status == status)
    if download_status:
        q = q.where(ScrapedVideoInfo.download_status == download_status)
    items, total, pages = await paginate(db, q.order_by(ScrapedVideoInfo.scraped_at.desc()), page, per_page)
    return {"scraped_videos": [{
        "id": v.id, "source_url": v.source_url, "title": v.title,
        "description": v.description, "cover_url": v.cover_url,
        "video_url": v.video_url, "tags": v.tags,
        "scraped_at": v.scraped_at.isoformat() if v.scraped_at else None,
        "status": v.status, "download_status": v.download_status,
        "download_progress": v.download_progress, "local_filename": v.local_filename,
        "is_m3u8": v.is_m3u8, "video_id": v.video_id, "resolution": v.resolution,
        "pipeline_state": v.pipeline_state, "error_code": v.error_code,
        "error_message": v.error_message,
    } for v in items],
        "total": total, "pages": pages, "current_page": page, "per_page": per_page}


@router.get("/scraped/{scraped_id}/attempts")
async def get_scrape_attempts(scraped_id: int, db: AsyncSession = Depends(get_db),
                              _: User = Depends(require_admin)):
    if not await db.get(ScrapedVideoInfo, scraped_id):
        raise HTTPException(404)
    attempts = (await db.execute(
        select(ScrapeAttempt).where(ScrapeAttempt.scraped_id == scraped_id)
        .order_by(ScrapeAttempt.started_at.desc())
    )).scalars().all()
    return {"attempts": [{
        "id": a.id, "phase": a.phase, "status": a.status, "progress": a.progress,
        "error_code": a.error_code, "error_message": a.error_message,
        "started_at": a.started_at.isoformat() if a.started_at else None,
        "finished_at": a.finished_at.isoformat() if a.finished_at else None,
    } for a in attempts]}


class ImportIn(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None


class ScrapedUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None


# ── 下载任务 ──


async def _run_download(scraped_id: int, source_url: str):
    try:
        await asyncio.wait_for(
            _do_download(scraped_id, source_url),
            timeout=settings.SCRAPE_JOB_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning("scraper_download_timeout", scraped_id=scraped_id)
        # 清理半成品（部分下载的 mp4 / 未完成的 HLS 目录），与失败分支保持一致
        mp4_path = settings.UPLOAD_FOLDER / f"scraped_{scraped_id}.mp4"
        hls_dir = settings.UPLOAD_FOLDER / "hls" / str(scraped_id)
        if mp4_path.exists():
            mp4_path.unlink(missing_ok=True)
        shutil.rmtree(hls_dir, ignore_errors=True)
        from app.database import AsyncSessionLocal
        from app.models import ScrapeAttempt
        async with AsyncSessionLocal() as db:
            await db.execute(update(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id)
                             .values(download_status="failed", download_progress=0,
                                     download_queued_at=None,
                                     pipeline_state="failed", error_code="download_timeout",
                                     error_message="Download timed out"))
            await db.execute(update(ScrapeAttempt).where(
                ScrapeAttempt.scraped_id == scraped_id, ScrapeAttempt.status == "running")
                .values(status="failed", error_code="download_timeout",
                        error_message="Download timed out",
                        finished_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            await db.commit()


_DOWNLOAD_RETRIES = 3


def _is_non_transient_network_error(err: Exception) -> bool:
    """硬性网络不可达（非 transient）：不重试，避免无意义重试。

    例如 Errno 101 Network is unreachable / 无法解析主机等，往往是主机无出网/需代理，
    立即失败并给出可操作提示更清楚。
    """
    msg = str(err).lower()
    if "network is unreachable" in msg or "nodename nor servname" in msg \
            or "name or service not known" in msg or "temporary failure in name resolution" in msg:
        return True
    # yt-dlp 包裹的 DownloadError 需要看内部原因
    cause = getattr(err, "msg", None) or str(getattr(err, "cause", ""))
    blob = f"{msg} {cause}".lower()
    if "network is unreachable" in blob or "nodename nor servname" in blob \
            or "name or service not known" in blob or "temporary failure in name resolution" in blob:
        return True
    return False


def _download_ytdlp(download_url: str, mp4_path: Path, ydl_opts: dict,
                    max_download_size: int):
    """执行 yt-dlp 下载（可重试，transient 错误重试；硬性不可达立即失败）。返回落地路径。"""
    import yt_dlp

    last_err: Exception | None = None
    for attempt in range(1, _DOWNLOAD_RETRIES + 1):
        # 每次重试前清理残留文件，避免 yt-dlp 复用/合并旧文件
        if mp4_path.exists():
            mp4_path.unlink(missing_ok=True)
        opts = dict(ydl_opts)
        opts["retries"] = 3  # yt-dlp 内部重试分片
        opts["fragment_retries"] = 3
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([download_url])
            if mp4_path.is_file() and mp4_path.stat().st_size > 0:
                return mp4_path
            last_err = RuntimeError("下载完成但文件不存在/为空")
        except Exception as e:  # noqa: BLE001
            last_err = e
            if _is_non_transient_network_error(e):
                # 无出网/需代理等硬性网络错误：不重试，给出可操作提示
                logger.error(
                    "scraper_download_fatal_network",
                    attempt=attempt, error=str(e)[:500],
                    hint="主机无直接出网或目标不可达；如应经代理请配置 SCRAPER_EGRESS_PROXY",
                )
                raise e
            logger.warning("scraper_download_attempt_failed",
                           attempt=attempt, of=_DOWNLOAD_RETRIES, error=str(e)[:500])
        if attempt < _DOWNLOAD_RETRIES:
            time.sleep(2 * attempt)
    raise last_err or RuntimeError("下载失败")



async def _do_download(scraped_id: int, source_url: str):
    from app.database import AsyncSessionLocal
    from app.models import ScrapeAttempt

    mp4_name = f"scraped_{scraped_id}.mp4"
    mp4_path = settings.UPLOAD_FOLDER / mp4_name
    hls_dir = settings.UPLOAD_FOLDER / "hls" / str(scraped_id)

    async def set_state(progress: int, status: str = "downloading"):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        async with AsyncSessionLocal() as db:
            await db.execute(update(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id)
                             .values(download_progress=progress, download_status=status))
            await db.execute(update(ScrapeAttempt).where(ScrapeAttempt.id == attempt_id)
                             .values(progress=progress, heartbeat_at=now))
            await db.commit()

    async with AsyncSessionLocal() as db:
        scraped = (await db.execute(
            select(ScrapedVideoInfo)
            .where(ScrapedVideoInfo.id == scraped_id)
            .with_for_update()
        )).scalar_one_or_none()
        if not scraped or scraped.download_status != "downloading":
            logger.info("scraper_download_skipped_stale_job", scraped_id=scraped_id)
            return
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        attempt = ScrapeAttempt(
            scraped_id=scraped_id,
            phase="download",
            status="running",
            heartbeat_at=now,
        )
        db.add(attempt)
        scraped.download_queued_at = None
        scraped.pipeline_state = "downloading"
        scraped.error_code = None
        scraped.error_message = None
        await db.commit()
        await db.refresh(attempt)
        attempt_id = attempt.id

    reservation_token = None
    try:
        _require_scraper_egress_proxy()
        loop = asyncio.get_running_loop()
        download_url = source_url
        if _is_91pn_url(source_url):
            _, _, _, download_url, _, _, _ = await loop.run_in_executor(
                None, lambda: _extract_91pn(source_url))
            media_ok, media_reason = await _validate_public_http_url(download_url)
            if not media_ok:
                raise RuntimeError(f"抓取到的视频地址不安全: {media_reason}")
        elif _is_hsex_url(source_url):
            _, _, _, download_url, _, _, _ = await loop.run_in_executor(
                None, lambda: _extract_hsex(source_url))
            media_ok, media_reason = await _validate_public_http_url(download_url)
            if not media_ok:
                raise RuntimeError(f"抓取到的视频地址不安全: {media_reason}")
        progress_state = {"val": 0}
        downloaded_by_format = {}
        max_download_size = settings.MAX_SCRAPE_DOWNLOAD_SIZE
        reservation_token = await asyncio.to_thread(
            reserve_storage, max_download_size * 2
        )
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(ScrapeAttempt).where(ScrapeAttempt.id == attempt_id)
                .values(storage_reservation_token=reservation_token)
            )
            await db.commit()

        def progress_hook(d):
            if d["status"] == "downloading":
                info = d.get("info_dict") or {}
                format_key = str(
                    info.get("format_id") or d.get("filename") or "download"
                )
                done = d.get("downloaded_bytes") or 0
                _track_download_size(
                    downloaded_by_format,
                    format_key,
                    done,
                    max_download_size,
                )
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if total > 0:
                    pct = min(int(done / total * 75), 75)
                    if pct > progress_state["val"]:
                        progress_state["val"] = pct
                        asyncio.run_coroutine_threadsafe(set_state(pct), loop)

        ydl_opts = {
            "quiet": True, "no_warnings": True, "noplaylist": True,
            "outtmpl": str(mp4_path),
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
            "merge_output_format": "mp4",
            "max_filesize": max_download_size,
            "concurrent_fragment_downloads": 1,
            "socket_timeout": 30,
            "progress_hooks": [progress_hook],
        }
        # 显式传 proxy（未配置 -> "" -> yt-dlp __noproxy__ 直连，覆盖 env 代理回退）
        ydl_opts["proxy"] = _yt_dlp_proxy()
        if settings.YT_COOKIES_FILE:
            ydl_opts["cookiefile"] = settings.YT_COOKIES_FILE

        await loop.run_in_executor(
            None, _download_ytdlp, download_url, mp4_path, ydl_opts, max_download_size,
        )
        if mp4_path.stat().st_size > max_download_size:
            raise ScrapeDownloadTooLarge("下载超过允许的最大文件大小")
        await set_state(80)

        hls_dir.mkdir(parents=True, exist_ok=True)
        from app.tasks import build_hls
        if not await build_hls(str(mp4_path), hls_dir):
            raise RuntimeError("ffmpeg 切片失败")
        await set_state(95)

        async with AsyncSessionLocal() as db:
            await db.execute(update(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id).values(
                download_status="done", download_progress=100, local_filename=mp4_name,
                download_queued_at=None, pipeline_state="ready",
            ))
            await db.execute(update(ScrapeAttempt).where(ScrapeAttempt.id == attempt_id).values(
                status="succeeded", progress=100,
                finished_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            await db.commit()

    except Exception as e:
        logger.warning("scraper_download_failed", scraped_id=scraped_id, error=str(e))
        shutil.rmtree(hls_dir, ignore_errors=True)
        if mp4_path.exists():
            mp4_path.unlink(missing_ok=True)
        if isinstance(e, StorageQuotaExceeded):
            error_code = "storage_quota_exceeded"
        elif isinstance(e, ScrapeDownloadTooLarge):
            error_code = "download_too_large"
        elif "ffmpeg" in str(e).lower() or "切片" in str(e):
            error_code = "hls_failed"
        else:
            error_code = "download_failed"
        async with AsyncSessionLocal() as db:
            await db.execute(update(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id).values(
                download_status="failed", download_progress=0, pipeline_state="failed",
                download_queued_at=None,
                error_code=error_code, error_message=str(e)[:1000]))
            await db.execute(update(ScrapeAttempt).where(ScrapeAttempt.id == attempt_id).values(
                status="failed", progress=0, error_code=error_code,
                error_message=str(e)[:1000],
                finished_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            await db.commit()
    finally:
        if reservation_token:
            try:
                await asyncio.to_thread(
                    release_storage_reservation, reservation_token
                )
            except Exception as e:
                logger.warning(
                    "scrape_storage_reservation_release_failed",
                    scraped_id=scraped_id,
                    reservation=reservation_token,
                    error=str(e),
                )
            else:
                try:
                    async with AsyncSessionLocal() as db:
                        await db.execute(
                            update(ScrapeAttempt)
                            .where(
                                ScrapeAttempt.id == attempt_id,
                                ScrapeAttempt.storage_reservation_token
                                == reservation_token,
                            )
                            .values(storage_reservation_token=None)
                        )
                        await db.commit()
                except Exception as e:
                    logger.warning(
                        "scrape_storage_reservation_state_cleanup_failed",
                        scraped_id=scraped_id,
                        reservation=reservation_token,
                        error=str(e),
                    )


@router.post("/scraped/{scraped_id}/download")
async def start_download(scraped_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    try:
        _require_scraper_egress_proxy()
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    # SELECT FOR UPDATE 防止并发重复启动
    scraped = (await db.execute(
        select(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id).with_for_update()
    )).scalar_one_or_none()
    if not scraped:
        raise HTTPException(404)
    if scraped.download_status == "downloading":
        raise HTTPException(400, "已在下载中")
    if not scraped.source_url:
        raise HTTPException(400, "无视频地址")
    scraped.download_status = "downloading"
    scraped.download_progress = 0
    scraped.pipeline_state = "queued"
    scraped.download_queued_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()
    attempt_count = (await db.execute(
        select(func.count()).select_from(ScrapeAttempt)
        .where(ScrapeAttempt.scraped_id == scraped_id)
    )).scalar_one()
    from app.task_queue import enqueue
    try:
        await enqueue("download_scraped_video", scraped_id, scraped.source_url,
                      _job_id=f"scrape-download-{scraped_id}-attempt-{attempt_count + 1}")
    except Exception as e:
        scraped.download_status = "failed"
        scraped.download_progress = 0
        scraped.pipeline_state = "failed"
        scraped.download_queued_at = None
        scraped.error_code = "queue_unavailable"
        scraped.error_message = str(e)[:1000]
        await db.commit()
        raise HTTPException(503, "任务队列不可用，请稍后重试")
    return {"message": "下载任务已启动"}


@router.get("/scraped/{scraped_id}/progress")
async def get_progress(scraped_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    scraped = await db.get(ScrapedVideoInfo, scraped_id)
    if not scraped:
        raise HTTPException(404)
    return {"download_status": scraped.download_status, "download_progress": scraped.download_progress,
            "local_filename": scraped.local_filename, "pipeline_state": scraped.pipeline_state,
            "error_code": scraped.error_code, "error_message": scraped.error_message}


async def _attach_scraped_hls(scraped_id: int, video: Video, db: AsyncSession) -> None:
    src_hls = settings.UPLOAD_FOLDER / "hls" / str(scraped_id)
    dst_hls = settings.UPLOAD_FOLDER / "hls" / str(video.id)
    if src_hls.exists() and not dst_hls.exists():
        shutil.move(str(src_hls), str(dst_hls))
    if dst_hls.exists() and not video.hls_ready:
        video.hls_ready = True
        await db.commit()
        await db.refresh(video)


@router.post("/scraped/{scraped_id}/import", status_code=201)
async def import_scraped_video(scraped_id: int, response: Response,
                               data: ImportIn = ImportIn(),
                               db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)):
    scraped = (await db.execute(
        select(ScrapedVideoInfo)
        .where(ScrapedVideoInfo.id == scraped_id)
        .with_for_update()
    )).scalar_one_or_none()
    if not scraped:
        raise HTTPException(404)
    if scraped.video_id is not None:
        video = (await db.execute(
            select(Video)
            .options(selectinload(Video.author_rel), selectinload(Video.category_rel))
            .where(Video.id == scraped.video_id)
        )).scalar_one_or_none()
        if not video:
            raise HTTPException(409, "已发布记录关联的视频不存在")
        await _attach_scraped_hls(scraped_id, video, db)
        response.status_code = 200
        return {"message": "视频已发布", "video": video.to_dict()}
    if scraped.download_status != "done":
        raise HTTPException(400, "请先下载视频")
    if not scraped.local_filename:
        raise HTTPException(409, "下载文件不存在，请重新下载")

    mp4_path = settings.UPLOAD_FOLDER / scraped.local_filename
    if not mp4_path.is_file():
        raise HTTPException(409, "下载文件不存在，请重新下载")
    duration, width, height = 0, 0, 0
    from app.routes.video.helpers import _probe_media
    width, height, duration = await _probe_media(mp4_path)

    cover_value = scraped.cover_url
    if cover_value and cover_value.startswith("http"):
        local_cover = await _download_cover(scraped_id, cover_value, scraped.source_url or "")
        if local_cover:
            cover_value = local_cover
            scraped.cover_url = local_cover

    video = Video(
        title=data.title or scraped.title or "Untitled",
        description=data.description if data.description is not None else (scraped.description or ""),
        tags=scraped.tags or "", page_url=scraped.source_url,
        cover_image=cover_value, duration=duration,
        hls_ready=False,
        user_id=admin.id, author_rel=admin, status="approved",
        filename=scraped.local_filename,
        file_size=mp4_path.stat().st_size if mp4_path.exists() else 0,
        width=width, height=height,
        source_url=None,
    )
    db.add(video)
    await db.flush()
    scraped.status = "published"
    scraped.video_id = video.id
    await db.commit()
    await db.refresh(video)

    await _attach_scraped_hls(scraped_id, video, db)

    return {"message": "Video published successfully", "video": video.to_dict()}


@router.put("/scraped/{scraped_id}")
async def update_scraped(scraped_id: int, data: ScrapedUpdate,
                         db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    scraped = await db.get(ScrapedVideoInfo, scraped_id)
    if not scraped:
        raise HTTPException(404)
    if data.title is not None:
        scraped.title = data.title.strip()
    if data.description is not None:
        scraped.description = data.description
    await db.commit()
    return {"message": "Updated", "title": scraped.title, "description": scraped.description}


def _remove_scraped_files(scraped: ScrapedVideoInfo) -> None:
    published = scraped.status == "published"
    if scraped.local_filename and not published:
        path = settings.UPLOAD_FOLDER / scraped.local_filename
        if path.exists():
            path.unlink(missing_ok=True)
    hls_dir = settings.UPLOAD_FOLDER / "hls" / str(scraped.id)
    if hls_dir.exists():
        shutil.rmtree(hls_dir, ignore_errors=True)
    cover = scraped.cover_url
    if cover and not cover.startswith("http") and not published:
        path = settings.UPLOAD_FOLDER / cover
        if path.exists():
            path.unlink(missing_ok=True)


@router.delete("/scraped/{scraped_id}")
async def delete_scraped(scraped_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    scraped = (await db.execute(
        select(ScrapedVideoInfo)
        .where(ScrapedVideoInfo.id == scraped_id)
        .with_for_update()
    )).scalar_one_or_none()
    if not scraped:
        raise HTTPException(404)
    if scraped.download_status == "downloading":
        raise HTTPException(409, "下载中的记录不能删除")
    _remove_scraped_files(scraped)
    await db.delete(scraped)
    await db.commit()
    return {"message": "Deleted"}


class BatchIds(BaseModel):
    video_ids: list[int]


@router.post("/scraped/batch-download")
async def batch_download_scraped(data: BatchIds, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    try:
        _require_scraper_egress_proxy()
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    items = (await db.execute(select(ScrapedVideoInfo).where(
        ScrapedVideoInfo.id.in_(data.video_ids),
        ScrapedVideoInfo.download_status.in_(["none", "failed"]))
        .with_for_update())).scalars().all()
    attempt_counts = {}
    for s in items:
        attempt_counts[s.id] = (await db.execute(
            select(func.count()).select_from(ScrapeAttempt)
            .where(ScrapeAttempt.scraped_id == s.id)
        )).scalar_one()
        s.download_status = "downloading"
        s.download_progress = 0
        s.pipeline_state = "queued"
        s.download_queued_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()

    started = 0
    from app.task_queue import enqueue
    for s in items:
        try:
            await enqueue("download_scraped_video", s.id, s.source_url,
                          _job_id=f"scrape-download-{s.id}-attempt-{attempt_counts[s.id] + 1}")
            started += 1
        except Exception as e:
            s.download_status = "failed"
            s.download_progress = 0
            s.pipeline_state = "failed"
            s.download_queued_at = None
            s.error_code = "queue_unavailable"
            s.error_message = str(e)[:1000]
    await db.commit()
    return {"message": f"已启动 {started} 个下载任务", "started": started,
            "queue_failed": len(items) - started}


@router.post("/scraped/batch-delete")
async def batch_delete_scraped(data: BatchIds, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    items = (await db.execute(
        select(ScrapedVideoInfo)
        .where(ScrapedVideoInfo.id.in_(data.video_ids))
        .with_for_update()
    )).scalars().all()
    if any(item.download_status == "downloading" for item in items):
        raise HTTPException(409, "下载中的记录不能删除")
    for item in items:
        _remove_scraped_files(item)
        await db.delete(item)
    await db.commit()
    return {"message": f"成功删除 {len(items)} 条记录", "success_count": len(items)}


# ── M3U8 代理 ──


@router.get("/proxy")
async def proxy_m3u8(url: str, _: User = Depends(require_admin)):
    import urllib.parse
    ok, reason = await _validate_public_http_url(url)
    if not ok:
        raise HTTPException(400, reason)
    proxy = settings.YT_PROXY
    try:
        async with _get_session().get(url, headers={"Referer": url},
                                   proxy=proxy, ssl=False, max_redirects=5,
                                   timeout=aiohttp.ClientTimeout(total=15)) as r:
                content_type = r.headers.get("Content-Type", "application/octet-stream")
                body = await r.content.read(5 * 1024 * 1024 + 1)
                if len(body) > 5 * 1024 * 1024:
                    raise HTTPException(502, "资源过大，超出代理上限")

        if "mpegurl" in content_type or url.endswith(".m3u8"):
            text = body.decode("utf-8", errors="replace")
            base = url.rsplit("/", 1)[0] + "/"
            lines = []
            for line in text.splitlines():
                if line and not line.startswith("#"):
                    abs_url = line if line.startswith("http") else base + line
                    line = f"/api/admin/proxy?url={urllib.parse.quote(abs_url, safe='')}"
                lines.append(line)
            body = "\n".join(lines).encode()
            content_type = "application/vnd.apple.mpegurl"

        return Response(content=body, media_type=content_type,
                        headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-cache"})
    except Exception as e:
        logger.warning("admin_proxy_failed", url=url[:120], error=str(e))
        raise HTTPException(502, f"代理请求失败: {e}")


@router.get("/scraped/{scraped_id}/hls/{filename}")
async def serve_scraped_hls(scraped_id: int, filename: str, _: User = Depends(require_admin)):
    """下载完成后的 HLS 预览（import 前）"""
    path = settings.UPLOAD_FOLDER / "hls" / str(scraped_id) / filename
    if not path.exists():
        raise HTTPException(404)
    ct = "application/vnd.apple.mpegurl" if filename.endswith(".m3u8") else "video/mp2t"
    return FileResponse(path, media_type=ct)

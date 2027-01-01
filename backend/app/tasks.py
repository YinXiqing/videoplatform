"""后台任务定义（转码、下载）——由 ARQ Worker 执行"""

import asyncio
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from app.logger import logger
from app.routes.video.helpers import get_ffmpeg_exe, get_ffprobe_exe
from app.storage import (
    StorageQuotaExceeded,
    release_storage_reservation,
    reserve_storage,
)
from config import settings

SCRAPE_JOB_TIMEOUT_SECONDS = settings.SCRAPE_JOB_TIMEOUT_SECONDS


async def _probe(src_path: str) -> dict:
    """用 ffprobe 检测流编码与整体码率；失败返回空 dict"""
    def _run():
        try:
            r = subprocess.run(
                [get_ffprobe_exe(), "-v", "quiet", "-print_format", "json",
                 "-show_streams", "-show_format", src_path],
                capture_output=True, text=True, timeout=30,
            )
            if r.returncode != 0 or not r.stdout.strip():
                return {}
            return json.loads(r.stdout)
        except Exception as e:
            logger.warning("ffprobe_failed", src=src_path, error=str(e))
            return {}

    return await asyncio.get_running_loop().run_in_executor(None, _run)


async def build_hls(src_path: str, hls_dir: Path, progress_cb=None) -> bool:
    """把视频切片为单码率 HLS（保持原始分辨率）。

    策略：
    - 视频 h264 且音频 aac（或无音频）→ `-c copy` 直通，不损耗画质
    - 视频 h264 但音频非 aac → 视频直通，音频重编码为 aac
    - 其他编码（H.265/VP9/AV1 等）→ 重编码为 h264，码率尽量对齐源

    progress_cb(pct) 可选：传入时用 `-progress pipe:1` 解析 out_time_ms
    实时上报进度（0-99），供转码任务写库展示。
    """
    info = await _probe(src_path)
    streams = info.get("streams", [])
    vcodecs = {s.get("codec_name", "").lower() for s in streams if s.get("codec_type") == "video"}
    acodecs = {s.get("codec_name", "").lower() for s in streams if s.get("codec_type") == "audio"}

    video_h264 = bool(vcodecs) and vcodecs <= {"h264"}
    audio_ok = not acodecs or acodecs <= {"aac"}  # 无音轨也视为可直通

    if video_h264 and audio_ok:
        codec_args = ["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy"]
    elif video_h264:
        codec_args = ["-map", "0:v:0", "-map", "0:a:0?",
                      "-c:v", "copy", "-c:a", "aac", "-b:a", "128k"]
    else:
        # 重编码为浏览器可播的 h264；分辨率不变，码率对齐源（缺失则用 CRF 23）
        codec_args = ["-map", "0:v:0", "-map", "0:a:0?",
                      "-c:v", "libx264", "-preset", "veryfast"]
        bit_rate = str(info.get("format", {}).get("bit_rate") or "")
        if bit_rate.isdigit() and int(bit_rate) > 0:
            codec_args += ["-b:v", str(int(int(bit_rate) * 0.9)),
                           "-maxrate", bit_rate, "-bufsize", str(int(bit_rate) * 2)]
        else:
            codec_args += ["-crf", "23"]
        codec_args += ["-c:a", "aac", "-b:a", "128k"]

    m3u8_path = hls_dir / "index.m3u8"
    hls_dir.mkdir(parents=True, exist_ok=True)
    base_cmd = [
        get_ffmpeg_exe(), "-y", "-i", src_path, *codec_args,
        "-start_number", "0", "-hls_time", "10", "-hls_list_size", "0",
        "-hls_segment_filename", str(hls_dir / "seg%03d.ts"),
        "-f", "hls",
    ]

    loop = asyncio.get_running_loop()
    ok = False
    try:
        if progress_cb is None:
            def _run():
                return subprocess.run(
                    [*base_cmd, str(m3u8_path)], capture_output=True, timeout=1200)
            result = await loop.run_in_executor(None, _run)
            ok = result.returncode == 0
            if not ok:
                stderr_tail = (result.stderr or b"").decode(errors="replace")[-500:]
                logger.warning("hls_build_failed", src=src_path, stderr=stderr_tail)
        else:
            dur = float(info.get("format", {}).get("duration") or 0)
            def _run_progress():
                # stderr 落临时文件便于失败时取尾部；stdout 只承载 -progress 键值对
                with tempfile.NamedTemporaryFile(mode="w", delete=False,
                                                 suffix=".stderr") as errf:
                    err_path = errf.name
                proc = subprocess.Popen(
                    [*base_cmd, "-progress", "pipe:1", str(m3u8_path)],
                    stdout=subprocess.PIPE, stderr=open(err_path, "w"),
                    text=True, errors="replace")
                for line in proc.stdout:
                    if line.startswith("out_time_ms="):
                        try:
                            secs = int(line.split("=", 1)[1].strip()) / 1e6
                            if dur > 0 and secs > 0:
                                progress_cb(min(99, int(secs / dur * 100)))
                        except ValueError:
                            continue
                proc.wait()
                rc = proc.returncode
                if rc != 0:
                    with open(err_path, errors="replace") as f:
                        tail = f.read()[-500:]
                    logger.warning("hls_build_failed", src=src_path, rc=rc,
                                   stderr=tail)
                Path(err_path).unlink(missing_ok=True)
                return rc
            rc = await loop.run_in_executor(None, _run_progress)
            ok = rc == 0
    except Exception as e:
        logger.error("hls_build_error", src=src_path, error=str(e))
        ok = False

    if not ok:
        shutil.rmtree(hls_dir, ignore_errors=True)
    return ok


async def transcode_hls(video_id: int, src_path: str):
    """后台将上传视频转码为 HLS（单码率，原始分辨率）"""
    from app.database import AsyncSessionLocal
    from sqlalchemy import update
    from app.models import Video

    # 排队期间被下架/拒绝的视频直接跳过（文件已被清理，转码只会产生孤儿切片）
    async with AsyncSessionLocal() as db:
        video = await db.get(Video, video_id)
        if not video or video.status == "rejected":
            if video:
                video.transcode_status = "not_required"
                video.transcode_progress = 0
                video.transcode_error = None
                await db.commit()
            logger.info("transcode_skipped_rejected", video_id=video_id)
            return
        if video.hls_ready:
            video.transcode_status = "ready"
            video.transcode_progress = 100
            video.transcode_error = None
            await db.commit()
            logger.info("transcode_skipped_ready", video_id=video_id)
            return
        if not Path(src_path).is_file():
            video.transcode_status = "failed"
            video.transcode_progress = 0
            video.transcode_error = "源视频文件不存在，无法转码。"
            await db.commit()
            logger.warning("hls_transcode_source_missing",
                           video_id=video_id, src=src_path)
            return
        try:
            reservation_token = await asyncio.to_thread(
                reserve_storage, settings.MAX_UPLOAD_SIZE * 2
            )
        except StorageQuotaExceeded as e:
            video.transcode_status = "failed"
            video.transcode_progress = 0
            video.transcode_error = str(e)
            await db.commit()
            logger.warning("hls_transcode_storage_quota_exceeded",
                           video_id=video_id, error=str(e))
            return
        video.storage_reservation_token = reservation_token
        video.transcode_status = "processing"
        video.transcode_progress = 0
        video.transcode_error = None
        await db.commit()

    # 进度上报：ffmpeg 线程 → 事件循环，节流（≥2s 且进度递增）写库
    loop = asyncio.get_running_loop()
    last_pct = 0
    last_at = 0.0

    async def _set_progress(pct: int):
        nonlocal last_pct, last_at
        now = time.monotonic()
        if pct <= last_pct or now - last_at < 2.0:
            return
        last_pct, last_at = pct, now
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Video).where(Video.id == video_id)
                .values(transcode_status="processing", transcode_progress=pct))
            await db.commit()

    def _cb(pct: int):
        asyncio.run_coroutine_threadsafe(_set_progress(pct), loop)

    hls_dir = settings.UPLOAD_FOLDER / "hls" / str(video_id)
    try:
        hls_dir.mkdir(parents=True, exist_ok=True)
        ok = await build_hls(src_path, hls_dir, progress_cb=_cb)
    except Exception as e:
        logger.error("hls_transcode_task_error", video_id=video_id, error=str(e))
        ok = False

    async with AsyncSessionLocal() as db:
        # 转码期间被拒绝 → 丢弃切片
        video = await db.get(Video, video_id)
        if video and video.status == "rejected":
            if hls_dir.exists():
                shutil.rmtree(hls_dir, ignore_errors=True)
            video.transcode_status = "not_required"
            video.transcode_progress = 0
            video.transcode_error = None
            await db.commit()
            logger.info("transcode_discarded_rejected", video_id=video_id)
        else:
            await db.execute(
                update(Video).where(Video.id == video_id)
                .values(
                    hls_ready=ok,
                    transcode_progress=100 if ok else 0,
                    transcode_status="ready" if ok else "failed",
                    transcode_error=None if ok else "转码失败，请重试。",
                )
            )
            await db.commit()

    try:
        await asyncio.to_thread(release_storage_reservation, reservation_token)
    except Exception as e:
        logger.warning("transcode_storage_reservation_release_failed",
                       video_id=video_id, reservation=reservation_token,
                       error=str(e))
    else:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Video).where(Video.id == video_id)
                .values(storage_reservation_token=None)
            )
            await db.commit()

    if ok:
        logger.info("hls_ready", video_id=video_id)
    else:
        logger.warning("hls_transcode_failed", video_id=video_id)


async def download_scraped_video(scraped_id: int, source_url: str):
    """下载抓取的视频到本地"""
    from app.routes.admin.scraper import _run_download

    await _run_download(scraped_id, source_url)


async def recover_stale_background_jobs() -> int:
    """Fail only jobs whose queue timestamp or heartbeat has expired."""
    from datetime import datetime, timedelta, timezone
    import shutil

    from sqlalchemy import or_, select, update
    from app.database import AsyncSessionLocal
    from app.models import ScrapeAttempt, ScrapedVideoInfo, Video

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    stale_before = now - timedelta(
        seconds=settings.SCRAPE_JOB_TIMEOUT_SECONDS
        + settings.SCRAPE_JOB_RECOVERY_GRACE_SECONDS
    )
    stale_download_ids = []
    recovered = 0
    async with AsyncSessionLocal() as db:
        attempts = (await db.execute(
            select(ScrapeAttempt)
            .where(
                ScrapeAttempt.status == "running",
                or_(
                    ScrapeAttempt.heartbeat_at < stale_before,
                    (ScrapeAttempt.heartbeat_at.is_(None)
                     & (ScrapeAttempt.started_at < stale_before)),
                ),
            )
            .with_for_update(skip_locked=True)
        )).scalars().all()
        stale_attempt_ids = set()
        for attempt in attempts:
            stale_attempt_ids.add(attempt.scraped_id)
            attempt.status = "failed"
            attempt.error_code = "worker_interrupted"
            attempt.error_message = "下载任务长时间没有心跳，已标记为失败"
            attempt.finished_at = now

        active_attempt_ids = set((await db.execute(
            select(ScrapeAttempt.scraped_id)
            .where(
                ScrapeAttempt.status == "running",
                or_(
                    ScrapeAttempt.heartbeat_at >= stale_before,
                    (ScrapeAttempt.heartbeat_at.is_(None)
                     & (ScrapeAttempt.started_at >= stale_before)),
                ),
            )
        )).scalars().all())
        queued = (await db.execute(
            select(ScrapedVideoInfo)
            .where(
                ScrapedVideoInfo.download_status == "downloading",
                or_(
                    ScrapedVideoInfo.download_queued_at <= stale_before,
                    ScrapedVideoInfo.download_queued_at.is_(None),
                    ScrapedVideoInfo.id.in_(stale_attempt_ids),
                ),
            )
            .with_for_update(skip_locked=True)
        )).scalars().all()
        for scraped in queued:
            if scraped.id in active_attempt_ids:
                continue
            scraped.download_status = "failed"
            scraped.download_progress = 0
            scraped.download_queued_at = None
            scraped.pipeline_state = "failed"
            scraped.error_code = "worker_interrupted"
            scraped.error_message = "下载任务长时间没有进展，请重试"
            stale_download_ids.append(scraped.id)
            recovered += 1

        stale_transcodes = (await db.execute(
            select(Video)
            .where(
                Video.transcode_status == "processing",
                Video.updated_at < stale_before,
            )
            .with_for_update(skip_locked=True)
        )).scalars().all()
        stale_video_ids = []
        for video in stale_transcodes:
            video.transcode_status = "failed"
            video.transcode_progress = 0
            video.transcode_error = "转码任务长时间没有进展，请重试。"
            stale_video_ids.append(video.id)
            recovered += 1

        def remove_hls_directory(entity_id: int, kind: str) -> None:
            hls_dir = settings.UPLOAD_FOLDER / "hls" / str(entity_id)
            if not hls_dir.exists():
                return
            try:
                shutil.rmtree(hls_dir)
            except OSError as e:
                logger.warning(
                    "stale_hls_cleanup_failed",
                    entity_id=entity_id,
                    kind=kind,
                    path=str(hls_dir),
                    error=str(e),
                )

        for scraped_id in stale_download_ids:
            mp4_path = settings.UPLOAD_FOLDER / f"scraped_{scraped_id}.mp4"
            if mp4_path.exists():
                try:
                    mp4_path.unlink()
                except OSError as e:
                    logger.warning(
                        "stale_scrape_file_cleanup_failed",
                        scraped_id=scraped_id,
                        path=str(mp4_path),
                        error=str(e),
                    )
            remove_hls_directory(scraped_id, "scraped_video")
        for video_id in stale_video_ids:
            remove_hls_directory(video_id, "video")

        reservations_to_release = [
            ("attempt", attempt.id, attempt.storage_reservation_token)
            for attempt in (await db.execute(
                select(ScrapeAttempt).where(
                    ScrapeAttempt.status != "running",
                    ScrapeAttempt.storage_reservation_token.is_not(None),
                ).with_for_update(skip_locked=True)
            )).scalars().all()
        ]
        reservations_to_release.extend(
            ("video", video.id, video.storage_reservation_token)
            for video in (await db.execute(
                select(Video).where(
                    Video.transcode_status != "processing",
                    Video.storage_reservation_token.is_not(None),
                ).with_for_update(skip_locked=True)
            )).scalars().all()
        )
        await db.commit()
    for kind, entity_id, token in reservations_to_release:
        try:
            await asyncio.to_thread(release_storage_reservation, token)
        except Exception as e:
            logger.warning("stale_storage_reservation_release_failed",
                           reservation=token, error=str(e))
            continue
        model = ScrapeAttempt if kind == "attempt" else Video
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(model)
                .where(model.id == entity_id,
                       model.storage_reservation_token == token)
                .values(storage_reservation_token=None)
            )
            await db.commit()
    return recovered


async def sync_due_scrape_sources() -> int:
    """同步到期的已启用来源；供 ARQ cron 调用。"""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from app.database import AsyncSessionLocal
    from app.models import ScrapeSource, ScrapedVideoInfo
    from app.routes.admin.scrape_adapters import canonicalize_url, discover_source
    from app.routes.video.helpers import _validate_public_http_url

    synced = 0
    async with AsyncSessionLocal() as db:
        sources = (await db.execute(select(ScrapeSource).where(ScrapeSource.enabled.is_(True)))).scalars().all()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        due = [s for s in sources if not s.last_synced_at or
                s.last_synced_at <= now - timedelta(minutes=s.interval_minutes)]
        for source in due:
            try:
                ok, reason = await _validate_public_http_url(source.url)
                if not ok:
                    raise RuntimeError(reason)
                _, entries = await discover_source(source.url, source.adapter)
                for entry in entries:
                    url = canonicalize_url(entry.get("url", ""))
                    if not url:
                        continue
                    ok, _ = await _validate_public_http_url(url)
                    if not ok:
                        continue
                    existing = (await db.execute(select(ScrapedVideoInfo).where(
                        (ScrapedVideoInfo.canonical_url == url) |
                        ((ScrapedVideoInfo.canonical_url.is_(None)) & (ScrapedVideoInfo.source_url == url))
                    ))).scalar_one_or_none()
                    if not existing:
                        try:
                            async with db.begin_nested():
                                db.add(ScrapedVideoInfo(
                                    source_url=url,
                                    canonical_url=url,
                                    source_id=source.id,
                                    title=entry.get("title") or "Untitled",
                                ))
                                await db.flush()
                        except IntegrityError:
                            existing = (await db.execute(
                                select(ScrapedVideoInfo.id).where(
                                    ScrapedVideoInfo.canonical_url == url
                                )
                            )).scalar_one_or_none()
                            if existing is None:
                                raise
                source.last_synced_at = now
                source.last_error = None
                synced += 1
            except Exception as e:
                source.last_error = str(e)[:1000]
        await db.commit()
    return synced

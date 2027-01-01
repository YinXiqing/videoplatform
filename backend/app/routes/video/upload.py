"""视频上传"""

import uuid, asyncio, hashlib
from functools import wraps
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
import aiofiles
from app.deps import get_db, get_current_user
from app.models import Video, User
from app.logger import logger
from config import settings
from app.routes.video.helpers import (
    _ext, _check_video_magic, _check_image_magic,
    _probe_media, _extract_cover, _upload_cache,
)
from app.storage import (
    StorageQuotaExceeded,
    release_storage_reservation,
    reserve_storage,
)

router = APIRouter(tags=["video"])
MAX_COVER_SIZE = settings.MAX_COVER_SIZE


def _reserve_upload_storage(endpoint):
    @wraps(endpoint)
    async def wrapped(*args, **kwargs):
        video = kwargs.get("video")
        video_size = getattr(video, "size", None)
        video_reservation = (
            min(video_size, settings.MAX_UPLOAD_SIZE)
            if isinstance(video_size, int) and video_size >= 0
            else settings.MAX_UPLOAD_SIZE
        )
        try:
            token = await asyncio.to_thread(
                reserve_storage,
                video_reservation + settings.MAX_COVER_SIZE,
            )
        except StorageQuotaExceeded as e:
            raise HTTPException(507, str(e)) from e
        try:
            return await endpoint(*args, **kwargs)
        finally:
            try:
                await asyncio.to_thread(release_storage_reservation, token)
            except Exception as e:
                logger.warning(
                    "upload_storage_reservation_release_failed",
                    reservation=token,
                    error=str(e),
                )

    return wrapped


async def _read_cover_content(cover: UploadFile) -> bytes:
    content = await cover.read(MAX_COVER_SIZE + 1)
    if len(content) > MAX_COVER_SIZE:
        raise HTTPException(413, "封面图片太大")
    if not content or not _check_image_magic(content):
        raise HTTPException(400, "无效的封面图片内容")
    return content


@router.post("/upload", status_code=201)
@_reserve_upload_storage
async def upload_video(
    title: str = Form(..., max_length=255), description: str = Form("", max_length=5000),
    tags: str = Form(""), category: str = Form(""),
    video: UploadFile = File(...),
    cover: Optional[UploadFile] = File(None),
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
):
    ext = _ext(video.filename)
    if ext not in settings.ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(400, "无效的视频格式")

    first_chunk = await video.read(64 * 1024)  # 扩展首块到 64KB 检测
    if not first_chunk or not _check_video_magic(first_chunk):
        raise HTTPException(400, "文件内容与视频格式不匹配")

    filename = f"{uuid.uuid4().hex}.{ext}"
    video_path = settings.UPLOAD_FOLDER / filename
    total = len(first_chunk)
    hash_bytes = bytearray(first_chunk[:1024 * 1024])
    try:
        async with aiofiles.open(video_path, "wb") as f:
            await f.write(first_chunk)
            while chunk := await video.read(64 * 1024):
                total += len(chunk)
                if total > settings.MAX_UPLOAD_SIZE:
                    raise HTTPException(413, "文件太大")
                await f.write(chunk)
                if len(hash_bytes) < 1024 * 1024:
                    hash_bytes.extend(chunk[:1024 * 1024 - len(hash_bytes)])
    except HTTPException:
        if video_path.exists():
            video_path.unlink()
        raise
    except Exception:
        if video_path.exists():
            video_path.unlink()
        raise HTTPException(500, "上传失败")

    # ffprobe 二次校验 + 一次取齐 时长/宽高（宽高按旋转元数据修正，供横竖屏分类）
    width, height, duration = await _probe_media(video_path)
    if not width or not height:
        video_path.unlink()
        raise HTTPException(400, "无效的视频文件")

    # 已成功或正在保存的相同文件，拒绝重复提交。
    content_hash = hashlib.md5(bytes(hash_bytes)).hexdigest()
    dedup_key = (user.id, content_hash)
    if dedup_key in _upload_cache:
        video_path.unlink()
        raise HTTPException(429, "请勿重复提交，5 分钟内已上传相同文件")

    # 感知哈希去重：与站内视频比对，拦截重复内容与已下架内容（提取失败则跳过，不阻断上传）
    try:
        from app.fingerprints import analyze_upload
        verdict, fingerprints = await analyze_upload(db, str(video_path), duration)
    except Exception as e:
        logger.warning("fingerprint_skip", error=str(e))
        verdict, fingerprints = None, []
    if verdict == "banned":
        video_path.unlink()
        raise HTTPException(409, "该视频内容因违规已被平台下架，禁止再次上传")
    if verdict == "duplicate":
        video_path.unlink()
        raise HTTPException(409, "检测到与站内已有视频内容高度重复，请勿重复上传")

    # 分类校验：不存在则 400（提前于封面生成，失败无需清理封面文件）
    category_id = None
    if category.strip():
        from app.models import Category
        from sqlalchemy import select as sa_select
        cat = (await db.execute(
            sa_select(Category).where(Category.slug == category.strip())
        )).scalar_one_or_none()
        if not cat:
            video_path.unlink()
            raise HTTPException(400, "分类不存在")
        category_id = cat.id

    cover_content = None
    if cover and cover.filename:
        if _ext(cover.filename) not in settings.ALLOWED_IMAGE_EXTENSIONS:
            video_path.unlink()
            raise HTTPException(400, "无效的封面图片格式")
        try:
            cover_content = await _read_cover_content(cover)
        except HTTPException:
            video_path.unlink()
            raise

    cover_filename = None
    if cover_content:
        cover_filename = f"cover_{uuid.uuid4().hex}.{_ext(cover.filename)}"
        async with aiofiles.open(settings.UPLOAD_FOLDER / cover_filename, "wb") as f:
            await f.write(cover_content)
    else:
        auto_cover = f"cover_{uuid.uuid4().hex}.jpg"
        cover_ok = await _extract_cover(video_path, auto_cover)
        if cover_ok:
            cover_filename = auto_cover

    if dedup_key in _upload_cache:
        for name in (filename, cover_filename):
            if name:
                path = settings.UPLOAD_FOLDER / name
                if path.exists():
                    path.unlink()
        raise HTTPException(429, "请勿重复提交，5 分钟内已上传相同文件")
    reservation = object()
    _upload_cache[dedup_key] = reservation
    upload_persisted = False
    try:
        record = Video(title=title.strip(), description=description.strip(), tags=tags.strip(),
                       filename=filename, cover_image=cover_filename, file_size=total,
                       duration=duration, user_id=user.id, status="pending",
                       category_id=category_id, width=width, height=height,
                       transcode_status="queued")
        db.add(record)
        await db.flush()  # 拿到 record.id，供指纹入库
        if fingerprints:
            from app.models import VideoFingerprint
            for pos, h in fingerprints:
                db.add(VideoFingerprint(video_id=record.id, position=pos,
                                        phash=f"{h:016x}"))
        await db.commit()
        upload_persisted = True
        await db.refresh(record)
    except Exception:
        if not upload_persisted and _upload_cache.get(dedup_key) is reservation:
            _upload_cache.pop(dedup_key, None)
        if not upload_persisted:
            for name in (filename, cover_filename):
                if name:
                    path = settings.UPLOAD_FOLDER / name
                    if path.exists():
                        path.unlink()
        raise HTTPException(500, "上传失败，请重试")

    from app.task_queue import enqueue
    try:
        await enqueue("transcode_hls", record.id, str(settings.UPLOAD_FOLDER / filename))
    except RuntimeError:
        record.transcode_status = "failed"
        record.transcode_error = "任务队列暂不可用，请稍后重试。"
        await db.commit()
    return {"message": "Video uploaded successfully. Awaiting admin approval.", "video": record.to_dict()}

"""感知哈希去重 + 举报闭环 集成测试"""

import shutil
import subprocess
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal
from app.models import User, Video, Report, VideoFingerprint
from app.fingerprints import dhash64, hamming
from config import settings

USER1 = "testuser_dedup1"
USER2 = "testuser_dedup2"
USER3 = "testuser_dedup3"
ADMIN = "testuser_dedupadmin"
TITLE_PREFIX = "__dedup__"

_created_files: list[Path] = []


def _make_video_file(path: Path, rate: int = 10, size: str = "320x240", meta: str = ""):
    """生成 6 秒静态测试卡视频（testsrc2 图案非均匀，适合指纹测试）"""
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "lavfi", "-i", f"testsrc2=duration=6:size={size}:rate={rate}",
           "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast"]
    if meta:
        cmd += ["-metadata", f"comment={meta}"]
    cmd.append(str(path))
    subprocess.run(cmd, capture_output=True, check=True, timeout=60)
    _created_files.append(path)


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_dedup():
    yield
    async with AsyncSessionLocal() as db:
        videos = (await db.execute(
            Video.__table__.select().where(Video.title.like(f"{TITLE_PREFIX}%"))
        )).all()
        vids = [v.id for v in videos]
        fnames = [v.filename for v in videos] + [v.cover_image for v in videos if v.cover_image]
        if vids:
            await db.execute(delete(Report).where(Report.video_id.in_(vids)))
            await db.execute(delete(VideoFingerprint).where(VideoFingerprint.video_id.in_(vids)))
            await db.execute(delete(Video).where(Video.id.in_(vids)))
        for name in (USER1, USER2, USER3, ADMIN):
            await db.execute(delete(User).where(User.username == name))
        await db.commit()
    # 清理上传的本地文件与 HLS 目录
    for fn in fnames:
        if fn:
            try:
                (settings.UPLOAD_FOLDER / fn).unlink(missing_ok=True)
            except Exception:
                pass
    for vid in vids:
        shutil.rmtree(settings.UPLOAD_FOLDER / "hls" / str(vid), ignore_errors=True)
    for p in _created_files:
        try:
            p.unlink(missing_ok=True)
        except Exception:
            pass
    _created_files.clear()


async def _register_login(client, username):
    payload = {"username": username, "email": f"{username}@example.com", "password": "secret123"}
    res = await client.post("/api/auth/register", json=payload)
    assert res.status_code == 201, res.text
    res = await client.post("/api/auth/login", json={"username": username, "password": "secret123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


async def _make_admin():
    async with AsyncSessionLocal() as db:
        u = (await db.execute(select(User).where(User.username == ADMIN))).scalar_one()
        u.role = "admin"
        await db.commit()


async def _user_id(username: str) -> int:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User.id).where(User.username == username))).scalar_one()


async def _make_video(user_id: int, status: str = "approved", title: str = "举报目标") -> int:
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{TITLE_PREFIX} {title}", filename="__nofile__.mp4",
                  status=status, user_id=user_id)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


async def _upload(client, token, path: Path, title: str):
    with open(path, "rb") as f:
        return await client.post(
            "/api/video/upload",
            headers={"Authorization": f"Bearer {token}"},
            data={"title": title, "description": "", "tags": ""},
            files={"video": (path.name, f, "video/mp4")},
        )


# ---------- dHash 纯函数 ----------

def _frame(pixel) -> bytes:
    return bytes(pixel(x, y) for y in range(64) for x in range(64))


def test_dhash_deterministic():
    frame = _frame(lambda x, y: (x * 4 + y * 4) % 256)
    h1, u1 = dhash64(frame)
    h2, u2 = dhash64(frame)
    assert h1 == h2
    assert hamming(h1, h2) == 0
    assert not u1


def test_dhash_uniform_frame_skipped():
    for f in (_frame(lambda x, y: 0), _frame(lambda x, y: 128)):
        _, uniform = dhash64(f)
        assert uniform


def test_dhash_similar_frames_close():
    base = _frame(lambda x, y: (x * 4 + y * 4) % 256)
    noisy = bytearray(base)
    for i in range(0, len(noisy), 7):
        noisy[i] = min(255, noisy[i] + 5)
    h1, u1 = dhash64(base)
    h2, u2 = dhash64(bytes(noisy))
    assert not u1 and not u2
    assert hamming(h1, h2) <= 10


def test_hamming():
    assert hamming(0, 0xFFFFFFFFFFFFFFFF) == 64
    assert hamming(0, 0) == 0
    assert hamming(0b1010, 0b1000) == 1


# ---------- 上传去重 ----------

@pytest.mark.asyncio
async def test_upload_perceptual_duplicate_rejected(client):
    token = await _register_login(client, USER1)
    a = settings.UPLOAD_FOLDER / "__dedup_a.mp4"
    b = settings.UPLOAD_FOLDER / "__dedup_b.mp4"
    _make_video_file(a, rate=10)
    _make_video_file(b, rate=15, meta="reencode")  # 相同内容、不同编码参数 → md5 不同

    res = await _upload(client, token, a, f"{TITLE_PREFIX} 原版")
    assert res.status_code == 201, res.text
    vid = res.json()["video"]["id"]

    # 指纹已入库
    async with AsyncSessionLocal() as db:
        fps = (await db.execute(
            select(VideoFingerprint).where(VideoFingerprint.video_id == vid)
        )).scalars().all()
        assert len(fps) >= 2

    # 同内容再上传（md5 不同）→ 感知哈希拦截
    res = await _upload(client, token, b, f"{TITLE_PREFIX} 重复上传")
    assert res.status_code == 409, res.text
    assert "重复" in res.json()["detail"]


# ---------- 下架 → banned 指纹 → 拦截再上传 ----------

@pytest.mark.asyncio
async def test_takedown_blocks_reupload(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    token_a = await _register_login(client, ADMIN)
    await _make_admin()
    headers_a = {"Authorization": f"Bearer {token_a}"}

    a = settings.UPLOAD_FOLDER / "__dedup_c.mp4"
    _make_video_file(a, rate=10)
    res = await _upload(client, token1, a, f"{TITLE_PREFIX} 违规内容")
    assert res.status_code == 201, res.text
    vid = res.json()["video"]["id"]

    # USER2 举报 → 管理员下架
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "违法内容"},
                            headers={"Authorization": f"Bearer {token2}"})
    assert res.status_code == 201, res.text
    rid = res.json()["report_id"]
    res = await client.patch(f"/api/admin/reports/{rid}", json={"action": "take_down"},
                             headers=headers_a)
    assert res.status_code == 200, res.text

    # 视频被下架 + 指纹进黑名单
    async with AsyncSessionLocal() as db:
        v = await db.get(Video, vid)
        assert v.status == "rejected"
        fps = (await db.execute(
            select(VideoFingerprint).where(VideoFingerprint.video_id == vid)
        )).scalars().all()
        assert fps and all(f.banned for f in fps)
        # 下架即清理本地文件（快速下架）
        if v.filename:
            assert not (settings.UPLOAD_FOLDER / v.filename).exists()
        if v.cover_image:
            assert not (settings.UPLOAD_FOLDER / v.cover_image).exists()

    # 相同内容再上传（新文件）→ 被 banned 指纹拦截
    b = settings.UPLOAD_FOLDER / "__dedup_d.mp4"
    _make_video_file(b, rate=15, meta="reencode")
    res = await _upload(client, token1, b, f"{TITLE_PREFIX} 违规重传")
    assert res.status_code == 409, res.text
    assert "下架" in res.json()["detail"]


# ---------- 举报闭环：我的举报列表 + 批量结清 ----------

@pytest.mark.asyncio
async def test_my_reports_and_batch_resolution(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    token3 = await _register_login(client, USER3)
    # 注册限流为 3 次/分钟，重置后再注册第 4 个用户
    from app.limiter import limiter
    limiter.reset()
    token_a = await _register_login(client, ADMIN)
    await _make_admin()

    vid = await _make_video(await _user_id(USER1))

    # 两个用户各举报一次
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "垃圾广告", "detail": "垃圾"},
                            headers={"Authorization": f"Bearer {token2}"})
    assert res.status_code == 201, res.text
    rid2 = res.json()["report_id"]
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "其他"},
                            headers={"Authorization": f"Bearer {token3}"})
    assert res.status_code == 201, res.text
    rid3 = res.json()["report_id"]

    # 我的举报列表（待处理状态）
    res = await client.get("/api/video/report/mine",
                           headers={"Authorization": f"Bearer {token2}"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["total"] == 1
    r = data["reports"][0]
    assert r["id"] == rid2 and r["status"] == "pending"
    assert r["video_title"] == f"{TITLE_PREFIX} 举报目标"

    # 管理员处理 USER2 的举报 → 下架
    res = await client.patch(f"/api/admin/reports/{rid2}", json={"action": "take_down"},
                             headers={"Authorization": f"Bearer {token_a}"})
    assert res.status_code == 200, res.text

    # USER3 的举报被批量结清（闭环）
    res = await client.get("/api/video/report/mine",
                           headers={"Authorization": f"Bearer {token3}"})
    r3 = res.json()["reports"][0]
    assert r3["id"] == rid3 and r3["status"] == "resolved"
    assert r3["video_status"] == "rejected"

    # USER2 看到处理结果
    res = await client.get("/api/video/report/mine",
                           headers={"Authorization": f"Bearer {token2}"})
    r2 = res.json()["reports"][0]
    assert r2["status"] == "resolved"
    assert r2["resolved_at"] is not None

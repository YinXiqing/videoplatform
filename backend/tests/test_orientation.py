"""横竖屏检测：旋转元数据修正、探测、列表过滤、上传链路"""

import subprocess
import pytest

from app.routes.video.helpers import _apply_rotation, _probe_media, _rotation_from_stream
from config import settings

USER = "testuser_orient"
PREFIX = "__orient_test"


def _gen_video(path, w, h, transpose=False):
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi",
           "-i", f"color=c=blue:s={w}x{h}", "-t", "1",
           "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if transpose:
        cmd += ["-vf", "transpose=1"]  # 物理转置，输出即竖屏
    cmd += [str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


# ── 纯函数：旋转提取与修正 ──


def test_rotation_from_stream_container_tag():
    assert _rotation_from_stream({"tags": {"rotate": "90"}}) == 90.0
    assert _rotation_from_stream({"tags": {"rotate": "-90"}}) == -90.0
    assert _rotation_from_stream({"tags": {"rotate": "90°"}}) == 90.0
    assert _rotation_from_stream({"tags": {"rotate": "oops"}}) == 0.0
    assert _rotation_from_stream({"tags": {}}) == 0.0


def test_rotation_from_stream_side_data():
    assert _rotation_from_stream({"side_data_list": [{"rotation": -90}]}) == -90.0
    assert _rotation_from_stream(
        {"side_data_list": [{"rotation": 0, "displaymatrix": "..."}]}) == 0.0


def test_apply_rotation_plain():
    assert _apply_rotation(320, 180, 0) == (320, 180)
    assert _apply_rotation(320, 180, 180) == (320, 180)
    assert _apply_rotation(320, 180, 360) == (320, 180)


def test_apply_rotation_swaps_on_90():
    assert _apply_rotation(320, 180, 90) == (180, 320)
    assert _apply_rotation(320, 180, -90) == (180, 320)
    assert _apply_rotation(320, 180, 270) == (180, 320)


@pytest.mark.asyncio
async def test_probe_metadata_branch_via_monkeypatch(monkeypatch):
    """_probe_media 的旋转修正分支：模拟 ffprobe 返回 rotate 标签的流"""
    import json as _json
    fake = {
        "streams": [{"codec_type": "video", "width": 320, "height": 180,
                     "tags": {"rotate": "90"}}],
        "format": {"duration": "2.0"},
    }
    monkeypatch.setattr("subprocess.run", lambda *a, **k: type(
        "R", (), {"returncode": 0, "stdout": _json.dumps(fake)})())
    from app.routes.video import helpers
    w, h, dur = await helpers._probe_media("/fake.mp4")
    assert (w, h) == (180, 320)
    assert dur == 2


# ── 探测真实文件 ──


@pytest.mark.asyncio
async def test_probe_landscape():
    p = settings.UPLOAD_FOLDER / f"{PREFIX}_land.mp4"
    _gen_video(p, 320, 180)
    try:
        w, h, dur = await _probe_media(p)
        assert (w, h) == (320, 180)
        assert dur == 1
    finally:
        p.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_probe_true_portrait():
    p = settings.UPLOAD_FOLDER / f"{PREFIX}_port.mp4"
    _gen_video(p, 180, 320)
    try:
        w, h, _ = await _probe_media(p)
        assert (w, h) == (180, 320)
    finally:
        p.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_probe_invalid_returns_zero():
    p = settings.UPLOAD_FOLDER / f"{PREFIX}_bad.mp4"
    p.write_bytes(b"not a video")
    try:
        w, h, dur = await _probe_media(p)
        assert (w, h, dur) == (0, 0, 0)
    finally:
        p.unlink(missing_ok=True)


# ── 列表过滤 ──


async def _make_video(user_id: int, width: int, height: int, title: str) -> int:
    from app.database import AsyncSessionLocal
    from app.models import Video
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{PREFIX} {title}", filename="__nofile__.mp4",
                  status="approved", user_id=user_id, width=width, height=height)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


@pytest.mark.asyncio
async def test_list_orientation_filter(client):
    from app.database import AsyncSessionLocal
    from app.models import User, Video
    from sqlalchemy import select, delete
    from sqlalchemy.orm import selectinload

    res = await client.post("/api/auth/register", json={
        "username": USER, "email": f"{USER}@example.com", "password": "secret123"})
    assert res.status_code == 201
    async with AsyncSessionLocal() as db:
        uid = (await db.execute(select(User.id).where(User.username == USER))).scalar_one()

    ids = [
        await _make_video(uid, 320, 180, "land"),
        await _make_video(uid, 180, 320, "port"),
        await _make_video(uid, 0, 0, "legacy"),
    ]
    try:
        res = await client.get("/api/video/list", params={"orientation": "portrait"})
        assert res.status_code == 200
        titles = [v["title"] for v in res.json()["videos"]]
        assert f"{PREFIX} port" in titles
        assert f"{PREFIX} land" not in titles
        assert f"{PREFIX} legacy" not in titles  # 宽高未知的旧数据不归竖屏

        res = await client.get("/api/video/list", params={"orientation": "landscape"})
        titles = [v["title"] for v in res.json()["videos"]]
        assert f"{PREFIX} land" in titles
        assert f"{PREFIX} legacy" in titles  # 旧数据默认归横屏
        assert f"{PREFIX} port" not in titles

        res = await client.get("/api/video/list", params={"orientation": "square"})
        assert res.status_code == 422  # pattern 校验
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Video).where(Video.id.in_(ids)))
            await db.commit()


# ── 上传链路端到端 ──


@pytest.mark.asyncio
async def test_upload_rotation_metadata_video_is_portrait(client):
    from app.database import AsyncSessionLocal
    from app.models import Video, User
    from sqlalchemy import select, delete
    from sqlalchemy.orm import selectinload

    res = await client.post("/api/auth/register", json={
        "username": USER, "email": f"{USER}@example.com", "password": "secret123"})
    assert res.status_code == 201
    res = await client.post("/api/auth/login",
                            json={"username": USER, "password": "secret123"})
    token = res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    src = settings.UPLOAD_FOLDER / f"{PREFIX}_upload.mp4"
    _gen_video(src, 320, 180, transpose=True)  # 物理竖屏：180x320
    vid = None
    try:
        with open(src, "rb") as f:
            res = await client.post(
                "/api/video/upload", headers=headers,
                data={"title": f"{PREFIX} upload", "description": "", "tags": ""},
                files={"video": (src.name, f, "video/mp4")},
            )
        assert res.status_code == 201, res.text
        data = res.json()["video"]
        vid = data["id"]  # 先拿到 id 再断言，保证失败时 finally 也能清理
        # 物理竖屏视频：存储宽高应直接为竖屏
        assert data["width"] == 180 and data["height"] == 320
        assert data["orientation"] == "portrait"
    finally:
        src.unlink(missing_ok=True)
        async with AsyncSessionLocal() as db:
            if vid:
                v = (await db.execute(
                    select(Video).options(selectinload(Video.author_rel))
                    .where(Video.id == vid))).scalar_one_or_none()
                if v:
                    for fn in (v.filename, v.cover_image):
                        if fn:
                            (settings.UPLOAD_FOLDER / fn).unlink(missing_ok=True)
                    await db.execute(delete(Video).where(Video.id == vid))
                    await db.commit()

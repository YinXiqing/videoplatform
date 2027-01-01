"""限流（评论/举报）+ XFF 信任 + 转码进度回调 测试"""

import shutil
import subprocess
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal
from app.models import User, Video, Comment, Report
from app.tasks import build_hls
from app.routes.video.play import _client_ip
from config import settings

USER1 = "testuser_lim1"
USER2 = "testuser_lim2"
TITLE_PREFIX = "__lim__"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_limits():
    yield
    async with AsyncSessionLocal() as db:
        vids = [v.id for v in (await db.execute(
            Video.__table__.select().where(Video.title.like(f"{TITLE_PREFIX}%"))
        )).all()]
        if vids:
            await db.execute(delete(Comment).where(Comment.video_id.in_(vids)))
            await db.execute(delete(Report).where(Report.video_id.in_(vids)))
            await db.execute(delete(Video).where(Video.id.in_(vids)))
        for name in (USER1, USER2):
            await db.execute(delete(User).where(User.username == name))
        await db.commit()
    # 转码进度测试的残留文件
    for f in ("__prog_src.mp4",):
        (settings.UPLOAD_FOLDER / f).unlink(missing_ok=True)
    shutil.rmtree(settings.UPLOAD_FOLDER / "hls" / "__prog_test", ignore_errors=True)


async def _register_login(client, username):
    payload = {"username": username, "email": f"{username}@example.com", "password": "secret123"}
    res = await client.post("/api/auth/register", json=payload)
    assert res.status_code == 201, res.text
    res = await client.post("/api/auth/login", json={"username": username, "password": "secret123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


async def _user_id(username: str) -> int:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User.id).where(User.username == username))).scalar_one()


async def _make_video(
    user_id: int,
    status: str = "approved",
    filename: str = "__nofile__.mp4",
    cover_image: str | None = None,
    hls_ready: bool = False,
) -> int:
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{TITLE_PREFIX} video", filename=filename,
                  status=status, user_id=user_id,
                  cover_image=cover_image, hls_ready=hls_ready)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


@pytest.mark.asyncio
async def test_comment_rate_limit(client):
    token = await _register_login(client, USER1)
    h = {"Authorization": f"Bearer {token}"}
    vid = await _make_video(await _user_id(USER1))

    for i in range(10):
        res = await client.post(f"/api/video/comments/{vid}", json={"content": f"c{i}"}, headers=h)
        assert res.status_code == 201, res.text
    # 第 11 条触发 10/minute 限流
    res = await client.post(f"/api/video/comments/{vid}", json={"content": "overflow"}, headers=h)
    assert res.status_code == 429, res.text


@pytest.mark.asyncio
async def test_report_rate_limit(client):
    token = await _register_login(client, USER1)
    h = {"Authorization": f"Bearer {token}"}
    vid = await _make_video(await _user_id(USER1))

    for i in range(5):
        res = await client.post(f"/api/video/report/{vid}", json={"reason": "其他"}, headers=h)
        assert res.status_code in (200, 201), res.text
    # 第 6 次触发 5/minute 限流
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "其他"}, headers=h)
    assert res.status_code == 429, res.text


def test_client_ip_trust(monkeypatch):
    class FakeRequest:
        def __init__(self, headers, host):
            self.headers = headers
            self.client = SimpleNamespace(host=host) if host else None

    req = FakeRequest({"X-Forwarded-For": "1.2.3.4, 5.6.7.8"}, "10.0.0.1")

    monkeypatch.setattr(settings, "TRUST_PROXY", False)
    assert _client_ip(req) == "10.0.0.1"  # 直连：忽略 XFF，防伪造

    monkeypatch.setattr(settings, "TRUST_PROXY", True)
    assert _client_ip(req) == "1.2.3.4"   # 代理后：取 XFF 第一个

    assert _client_ip(FakeRequest({}, "10.0.0.2")) == "10.0.0.2"  # 无 XFF 回退
    assert _client_ip(FakeRequest({}, None)) == "unknown"


def test_worker_functions_accept_ctx():
    """回归：ARQ 总是把 ctx 传给任务函数（arq/worker.py run_job），
    包装函数签名必须含 ctx，否则所有队列任务静默失败。"""
    import inspect
    from app.worker import WorkerSettings
    for fn in WorkerSettings.functions:
        params = list(inspect.signature(fn).parameters)
        assert params and params[0] == "ctx", f"{fn.__name__} 缺少 ctx 参数: {params}"


@pytest.mark.asyncio
async def test_build_hls_progress_callback():
    src = settings.UPLOAD_FOLDER / "__prog_src.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", "testsrc2=duration=4:size=320x240:rate=15",
         "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(src)],
        check=True, capture_output=True, timeout=60)
    hls_dir = settings.UPLOAD_FOLDER / "hls" / "__prog_test"

    pcts: list[int] = []
    ok = await build_hls(str(src), hls_dir, progress_cb=pcts.append)

    assert ok
    assert (hls_dir / "index.m3u8").exists()
    assert pcts, "进度回调未触发"
    assert max(pcts) >= 90, f"进度未达到 90%: {pcts}"


@pytest.mark.asyncio
async def test_pending_video_media_is_private(client, tmp_path, monkeypatch):
    owner_token = await _register_login(client, USER1)
    other_token = await _register_login(client, USER2)
    video_id = await _make_video(
        await _user_id(USER1),
        status="pending",
        filename="pending.mp4",
        cover_image="pending.jpg",
        hls_ready=True,
    )
    (tmp_path / "pending.mp4").write_bytes(b"video")
    (tmp_path / "pending.jpg").write_bytes(b"cover")
    hls_dir = tmp_path / "hls" / str(video_id)
    hls_dir.mkdir(parents=True)
    (hls_dir / "index.m3u8").write_text("#EXTM3U\n")

    import importlib

    play_routes = importlib.import_module("app.routes.video.play")
    monkeypatch.setattr(
        play_routes,
        "settings",
        SimpleNamespace(UPLOAD_FOLDER=tmp_path, TRUST_PROXY=False),
    )

    async def record_view(_video_id):
        return True

    monkeypatch.setattr("app.counters.record_view", record_view)
    paths = [
        f"/api/video/stream/{video_id}",
        f"/api/video/file/{video_id}",
        f"/api/video/hls/{video_id}/index.m3u8",
        f"/api/video/cover/{video_id}",
    ]

    for path in paths[:3]:
        assert (await client.get(path)).status_code == 403
        assert (
            await client.get(path, headers={"Authorization": f"Bearer {other_token}"})
        ).status_code == 403
    assert (await client.get(paths[3])).status_code == 404
    assert (
        await client.get(paths[3], headers={"Authorization": f"Bearer {other_token}"})
    ).status_code == 404
    assert (
        await client.get(
            f"/api/video/download/{video_id}",
            headers={"Authorization": f"Bearer {other_token}"},
        )
    ).status_code == 403

    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    for path in paths[:3]:
        response = await client.get(path, headers=owner_headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
    assert (
        await client.get(paths[3], headers=owner_headers)
    ).headers["cache-control"] == "private, no-store"
    assert (
        await client.get(
            f"/api/video/download/{video_id}", headers=owner_headers
        )
    ).headers["cache-control"] == "private, no-store"

"""抓取模块安全与边界测试：URL SSRF 校验、错误分类、删除保护、端点鉴权/校验"""

import asyncio
import socket
import pytest
import httpx

from app.routes.video.helpers import _validate_public_http_url
from app.routes.admin.scraper import _friendly_scrape_error
from config import settings

ADMIN = "testuser_scraper_admin"


def test_91pn_adapter_extracts_page_metadata_and_hls(monkeypatch):
    from app.routes.video.helpers import _extract_91pn

    html = """
    <meta property="og:title" content="小仙女摇射三部曲 - 九色 91PORNY">
    <meta property="og:image" content="https://int.jiuimg.com/thumb/316619.jpg">
    <meta property="og:description" content="小仙女摇射三部曲 · 作者：qsxcgyyaaa · 来源：91 视频 · 时长 6:43">
    <script>{"url":"https://cdn2.jiuse3.cloud/s/1/hls/316619/index.m3u8"}</script>
    """

    class FakeResponse:
        text = html
        def raise_for_status(self):
            return None

    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: FakeResponse())
    result = _extract_91pn("https://91pn.com/v/7061cab4a57e41022c48")
    assert result[0] == "小仙女摇射三部曲"
    assert result[1] == "https://int.jiuimg.com/thumb/316619.jpg"
    assert result[2] == 403
    assert result[3].endswith("/index.m3u8")
    assert result[5] is True


# ── 单元测试：URL 公网校验 ──


def _fake_getaddrinfo(ip: str):
    async def fake(host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]
    return fake


@pytest.mark.asyncio
async def test_validate_url_scheme_and_hostname(monkeypatch):
    # 无需 DNS 的失败场景
    for bad, _why in [
        ("file:///etc/passwd", "不支持的协议"),
        ("ftp://example.com/x", "不支持的协议"),
        ("http://", "缺少主机名"),
        ("", "不能为空"),
    ]:
        ok, reason = await _validate_public_http_url(bad)
        assert not ok, bad


@pytest.mark.asyncio
async def test_validate_url_rejects_private_ips(monkeypatch):
    loop = asyncio.get_running_loop()
    for ip in ("127.0.0.1", "10.1.2.3", "192.168.1.1", "169.254.169.254", "0.0.0.0"):
        monkeypatch.setattr(loop, "getaddrinfo", _fake_getaddrinfo(ip))
        ok, reason = await _validate_public_http_url("http://example.com/video")
        assert not ok, ip
        assert "SSRF" in reason


@pytest.mark.asyncio
async def test_validate_url_rejects_ipv6_loopback(monkeypatch):
    loop = asyncio.get_running_loop()

    async def fake(host, port, **kwargs):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 0, 0, 0))]
    monkeypatch.setattr(loop, "getaddrinfo", fake)
    ok, _ = await _validate_public_http_url("http://example.com/video")
    assert not ok


@pytest.mark.asyncio
async def test_validate_url_allows_public(monkeypatch):
    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", _fake_getaddrinfo("93.184.216.34"))
    ok, reason = await _validate_public_http_url("https://example.com/video/1")
    assert ok, reason


# ── 单元测试：错误分类 ──


def test_friendly_error_cloudflare():
    msg = _friendly_scrape_error(
        Exception("ERROR: [generic] Got HTTP Error 403 caused by Cloudflare anti-bot challenge"))
    assert "反爬" in msg
    assert "不支持绕过" in msg


def test_friendly_error_404():
    assert "404" in _friendly_scrape_error(Exception("HTTP Error 404: Not Found"))


def test_friendly_error_timeout():
    assert "超时" in _friendly_scrape_error(Exception("Read timed out"))


def test_friendly_error_unsupported():
    assert "无法识别" in _friendly_scrape_error(Exception("Unsupported URL: https://x"))


def test_friendly_error_fallback_truncates():
    msg = _friendly_scrape_error(Exception("x" * 1000))
    assert msg.startswith("抓取失败")
    assert len(msg) <= 320


# ── 端点测试 ──


async def _register_login(client, username):
    payload = {"username": username, "email": f"{username}@example.com",
               "password": "secret123"}
    res = await client.post("/api/auth/register", json=payload)
    assert res.status_code == 201, res.text
    res = await client.post("/api/auth/login",
                            json={"username": username, "password": "secret123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


async def _make_admin(username: str):
    from app.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select
    async with AsyncSessionLocal() as db:
        u = (await db.execute(select(User).where(User.username == username))).scalar_one()
        u.role = "admin"
        await db.commit()


@pytest.mark.asyncio
async def test_scrape_rejects_private_url(client):
    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    res = await client.post("/api/admin/scrape",
                            json={"url": "http://127.0.0.1/internal"}, headers=headers)
    assert res.status_code == 400, res.text
    assert "SSRF" in res.json()["detail"]


@pytest.mark.asyncio
async def test_scrape_requires_admin(client):
    res = await client.post("/api/admin/scrape", json={"url": "https://example.com/v"})
    assert res.status_code == 401, res.text


@pytest.mark.asyncio
async def test_batch_scrape_blocks_private_but_counts_it(client):
    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    res = await client.post("/api/admin/scrape/batch",
                            json={"urls": ["http://127.0.0.1/x", "http://localhost/y"]},
                            headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["success"] == 0
    assert data["failed"] == 2
    assert all("SSRF" in d["reason"] for d in data["failed_details"])


@pytest.mark.asyncio
async def test_delete_published_keeps_video_files(client):
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo
    from sqlalchemy import delete

    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}

    mp4 = f"scraped_test_{ADMIN}.mp4"
    cover = f"cover_test_{ADMIN}.jpg"
    mp4_path = settings.UPLOAD_FOLDER / mp4
    cover_path = settings.UPLOAD_FOLDER / cover
    mp4_path.write_bytes(b"fake video bytes")
    cover_path.write_bytes(b"fake cover bytes")

    async with AsyncSessionLocal() as db:
        s = ScrapedVideoInfo(source_url="https://example.com/v", title="t",
                             local_filename=mp4, cover_url=cover,
                             download_status="done", status="published")
        db.add(s)
        await db.commit()
        await db.refresh(s)
        sid = s.id

    try:
        res = await client.delete(f"/api/admin/scraped/{sid}", headers=headers)
        assert res.status_code == 200, res.text
        # 已发布：文件归导入后的 Video 所有，删除抓取记录不得连带删除
        assert mp4_path.exists(), "published 记录删除后原片不应被删"
        assert cover_path.exists(), "published 记录删除后封面不应被删"
    finally:
        mp4_path.unlink(missing_ok=True)
        cover_path.unlink(missing_ok=True)
        async with AsyncSessionLocal() as db:
            await db.execute(delete(ScrapedVideoInfo).where(ScrapedVideoInfo.id == sid))
            await db.commit()

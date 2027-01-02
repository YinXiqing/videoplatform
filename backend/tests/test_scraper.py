"""抓取模块安全与边界测试：URL SSRF 校验、错误分类、删除保护、端点鉴权/校验"""

import asyncio
import socket
import uuid
import pytest

from app.routes.video.helpers import (
    _validate_public_http_url,
)
from app.routes.admin.scraper import (
    ScrapeDownloadTooLarge,
    _friendly_scrape_error,
    _track_download_size,
)
from config import settings

ADMIN = "testuser_scraper_admin"


def test_91pn_adapter_extracts_page_metadata_and_hls(monkeypatch):
    from app.routes.video import helpers

    html = """
    <meta property="og:title" content="小仙女摇射三部曲 - 九色 91PORNY">
    <meta property="og:image" content="https://int.jiuimg.com/thumb/316619.jpg">
    <meta property="og:description" content="小仙女摇射三部曲 · 作者：qsxcgyyaaa · 来源：91 视频 · 时长 6:43">
    <script>{"url":"https://cdn2.jiuse3.cloud/s/1/hls/316619/index.m3u8"}</script>
    """

    async def fake_fetch(_url, **_kwargs):
        return html.encode(), "text/html", _url

    monkeypatch.setattr(helpers, "_fetch_public_bytes", fake_fetch)
    result = helpers._extract_91pn("https://91pn.com/v/7061cab4a57e41022c48")
    assert result[0] == "小仙女摇射三部曲"
    assert result[1] == "https://int.jiuimg.com/thumb/316619.jpg"
    assert result[2] == 403
    assert result[3].endswith("/index.m3u8")
    assert result[5] is True


def test_91porn_strencode_template_still_works(monkeypatch):
    """老 91porn.com 模板（strencode2）应优先解析，不受新模板回退影响"""
    from app.routes.video import helpers

    html = """
    <h4 class="login_register_header">老模板标题</h4>
    <video poster="https://img.example/c.jpg"></video>
    <script>strencode2("%3Ciframe%20src%3D%22https%3A%2F%2Fcdn.example%2Fv.mp4%22%3E")</script>
    <script>var videoDuration = 125;</script>
    """

    async def fake_fetch(_url, **_kwargs):
        return html.encode(), "text/html", _url

    monkeypatch.setattr(helpers, "_fetch_public_bytes", fake_fetch)
    result = helpers._extract_91pn("https://91porn.com/viewvideo.php?videoid=abc")
    assert result[0] == "老模板标题"
    assert result[1] == "https://img.example/c.jpg"
    assert result[2] == 125
    assert result[3] == "https://cdn.example/v.mp4"
    assert result[5] is False  # 老模板为直链，非 m3u8


def test_91porny_new_template_falls_back_to_meta_parse(monkeypatch):
    """91porny.com 新模板（无 strencode2）：应回退到 og 元信息 + m3u8 解析"""
    from app.routes.video import helpers

    html = """
    <html><head>
      <meta property="og:title" content="07雪白大一小母狗">
      <meta property="og:image" content="https://int.ucloud166.xyz/thumb/1163822.jpg">
    </head><body>
      <video poster="https://int.ucloud166.xyz/thumb/1163822.jpg"
             src="https://cdn2.jiuse3.cloud/s/1798934400/EJztQ91vuL7GfULLyg3XPA/hls/1163822/index.m3u8"></video>
    </body></html>
    """

    async def fake_fetch(_url, **_kwargs):
        return html.encode(), "text/html", _url

    monkeypatch.setattr(helpers, "_fetch_public_bytes", fake_fetch)
    result = helpers._extract_91pn("https://91porny.com/video/view/29ef68f708dd4589160a")
    assert result[0] == "07雪白大一小母狗"
    assert result[1].endswith("/thumb/1163822.jpg")
    assert result[3].endswith("/index.m3u8")
    assert result[5] is True


def test_cloudflare_challenge_falls_back_to_curl_cffi(monkeypatch):
    """aiohttp 请求失败（直连超时/被墙）→ curl_cffi 指纹模拟成功拿到真实页面"""
    from app.routes.video import helpers

    real_html = """
    <html><head><meta property="og:title" content="CF后真实标题">
    <meta property="og:image" content="https://img.example/c.jpg"></head>
    <body><script>{"url":"https://cdn.example/hls/1/index.m3u8"}</script></body></html>
    """.encode()

    async def fake_fetch(_url, **_kwargs):
        raise TimeoutError()

    monkeypatch.setattr(helpers, "_fetch_public_bytes", fake_fetch)
    monkeypatch.setattr(helpers, "_fetch_page_curl_cffi",
                        lambda _u, _h: real_html)

    result = helpers._extract_91pn("https://91porny.com/video/view/xxx")
    assert result[0] == "CF后真实标题"
    assert result[5] is True


def test_cloudflare_challenge_raises_actionable_error(monkeypatch):
    """aiohttp 拿到 Cloudflare 验证页、curl_cffi 也失败 → 抛可操作的反爬错误"""
    from app.routes.video import helpers

    challenge_html = (
        b"<html><head><title>Just a moment...</title></head>"
        b"<body>__cf_chl_opt chl_api</body></html>"
    )

    async def fake_fetch(_url, **_kwargs):
        return challenge_html, "text/html", _url

    monkeypatch.setattr(helpers, "_fetch_public_bytes", fake_fetch)
    monkeypatch.setattr(helpers, "_fetch_page_curl_cffi", lambda _u, _h: None)

    with pytest.raises(RuntimeError) as ei:
        helpers._extract_91pn("https://91porny.com/video/view/xxx")
    assert "反爬保护" in str(ei.value)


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


@pytest.mark.asyncio
async def test_validate_url_allows_teredo_ipv6(monkeypatch):
    """Teredo IPv6 (2001::/32) 是公网可路由地址，不应被 SSRF 校验拦截。
    Python 3.11+ 把该前缀标记为 is_private=True，需用显式范围检查绕过。"""
    loop = asyncio.get_running_loop()

    async def fake(host, port, **kwargs):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001::68f4:2be7", 0, 0, 0))]

    monkeypatch.setattr(loop, "getaddrinfo", fake)
    ok, reason = await _validate_public_http_url("https://hsex.icu/video-1236111.htm")
    assert ok, f"Teredo IPv6 地址不应被拒绝，实际原因：{reason}"


def test_yt_proxy_only_uses_explicit_configured_proxy(monkeypatch):
    # 生产模式不配置代理也允许直连；配置了 SCRAPER_EGRESS_PROXY 才走显式代理
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "")
    assert settings.YT_PROXY is None

    proxy = "http://restricted-egress:3128"
    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", proxy)
    assert settings.YT_PROXY == proxy


@pytest.mark.asyncio
async def test_public_fetch_rechecks_redirect_target_and_blocks_private_host(monkeypatch):
    from app.routes.video import helpers

    resolved_hosts = []
    requested_urls = []

    async def resolve(hostname):
        resolved_hosts.append(hostname)
        if hostname == "public.example":
            return [("93.184.216.34", socket.AF_INET)]
        return []

    class RedirectResponse:
        status = 302
        headers = {"Location": "https://internal.example/secret"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

    class FakeSession:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def get(self, url, **_kwargs):
            requested_urls.append(url)
            return RedirectResponse()

    monkeypatch.setattr(helpers, "_resolve_public_addresses", resolve)
    monkeypatch.setattr(helpers.aiohttp, "ClientSession", FakeSession)

    with pytest.raises(ValueError, match="SSRF"):
        await helpers._fetch_public_bytes(
            "https://public.example/feed", max_bytes=1024
        )

    assert resolved_hosts == ["public.example", "internal.example"]
    assert requested_urls == ["https://public.example/feed"]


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


def test_scrape_download_size_limit_counts_all_formats():
    downloaded = {}
    assert _track_download_size(downloaded, "video", 60, 100) == 60
    assert _track_download_size(downloaded, "video", 80, 100) == 80
    with pytest.raises(ScrapeDownloadTooLarge):
        _track_download_size(downloaded, "audio", 21, 100)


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
async def test_batch_scrape_deduplicates_repeated_urls(client, monkeypatch):
    import importlib
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo
    from sqlalchemy import delete, select

    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    url = "https://scraper-test.invalid/repeated-video?utm_source=test"
    canonical_url = "https://scraper-test.invalid/repeated-video"
    scraper_routes = importlib.import_module("app.routes.admin.scraper")

    async def allow_public(_url):
        return True, ""

    def extract(_url, *_args):
        return "Scraped title", None, 30, "https://cdn.example.com/video.mp4", {}, False, None

    monkeypatch.setattr(scraper_routes, "_validate_public_http_url", allow_public)
    monkeypatch.setattr(scraper_routes, "_extract_source_with_retry", extract)

    try:
        response = await client.post(
            "/api/admin/scrape/batch",
            json={
                "urls": [
                    url,
                    "https://scraper-test.invalid/repeated-video",
                ]
            },
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["success"] == 1

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(ScrapedVideoInfo).where(
                        ScrapedVideoInfo.canonical_url == canonical_url
                    )
                )
            ).scalars().all()
            assert len(rows) == 1
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(ScrapedVideoInfo).where(ScrapedVideoInfo.source_url == url)
            )
            await db.commit()


@pytest.mark.asyncio
async def test_single_scrape_uses_canonical_url_for_repeat_detection(client, monkeypatch):
    import importlib
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo
    from sqlalchemy import delete, select

    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    canonical_url = "https://scraper-test.invalid/single-video"
    first_url = f"{canonical_url}?utm_campaign=launch"
    scraper_routes = importlib.import_module("app.routes.admin.scraper")
    extraction_calls = 0

    async def allow_public(_url):
        return True, ""

    def extract(_url, *_args):
        nonlocal extraction_calls
        extraction_calls += 1
        return "Scraped title", None, 30, "https://cdn.example.com/video.mp4", {}, False, None

    monkeypatch.setattr(scraper_routes, "_validate_public_http_url", allow_public)
    monkeypatch.setattr(scraper_routes, "_extract_source_with_retry", extract)

    try:
        first = await client.post(
            "/api/admin/scrape", json={"url": first_url}, headers=headers
        )
        assert first.status_code == 200, first.text

        duplicate = await client.post(
            "/api/admin/scrape", json={"url": canonical_url}, headers=headers
        )
        assert duplicate.status_code == 409
        assert extraction_calls == 1

        async with AsyncSessionLocal() as db:
            record = (
                await db.execute(
                    select(ScrapedVideoInfo).where(
                        ScrapedVideoInfo.source_url == first_url
                    )
                )
            ).scalar_one()
            assert record.canonical_url == canonical_url
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(ScrapedVideoInfo).where(
                    ScrapedVideoInfo.canonical_url == canonical_url
                )
            )
            await db.commit()


@pytest.mark.asyncio
async def test_import_is_atomic_and_rejects_duplicate_publish(client, monkeypatch):
    import importlib
    import shutil
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo, Video
    from app.routes.video import helpers
    from sqlalchemy import delete, select

    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    source_url = "https://scraper-test.invalid/import-once"
    filename = f"scraper_import_{ADMIN}.mp4"
    mp4_path = settings.UPLOAD_FOLDER / filename
    mp4_path.write_bytes(b"fake video")

    async with AsyncSessionLocal() as db:
        scraped = ScrapedVideoInfo(
            source_url=source_url,
            title="Imported video",
            local_filename=filename,
            download_status="done",
        )
        db.add(scraped)
        await db.commit()
        await db.refresh(scraped)
        scraped_id = scraped.id

    source_hls = settings.UPLOAD_FOLDER / "hls" / str(scraped_id)
    source_hls.mkdir(parents=True)
    (source_hls / "index.m3u8").write_text("#EXTM3U\n")

    async def probe_media(_path):
        return 640, 360, 30

    monkeypatch.setattr(helpers, "_probe_media", probe_media)
    video_id = None
    try:
        response = await client.post(
            f"/api/admin/scraped/{scraped_id}/import", json={}, headers=headers
        )
        assert response.status_code == 201, response.text
        video_id = response.json()["video"]["id"]
        assert response.json()["video"]["hls_ready"] is True

        published_hls = settings.UPLOAD_FOLDER / "hls" / str(video_id)
        shutil.move(str(published_hls), str(source_hls))
        async with AsyncSessionLocal() as db:
            video = await db.get(Video, video_id)
            video.hls_ready = False
            await db.commit()

        duplicate = await client.post(
            f"/api/admin/scraped/{scraped_id}/import", json={}, headers=headers
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["video"]["id"] == video_id
        assert duplicate.json()["video"]["hls_ready"] is True

        async with AsyncSessionLocal() as db:
            persisted = await db.get(ScrapedVideoInfo, scraped_id)
            assert persisted.status == "published"
            assert persisted.video_id == video_id
            videos = (
                await db.execute(select(Video).where(Video.page_url == source_url))
            ).scalars().all()
            assert len(videos) == 1
        assert not source_hls.exists()
        assert (settings.UPLOAD_FOLDER / "hls" / str(video_id)).exists()
    finally:
        async with AsyncSessionLocal() as db:
            if video_id is not None:
                await db.execute(delete(Video).where(Video.id == video_id))
            await db.execute(
                delete(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id)
            )
            await db.commit()
        mp4_path.unlink(missing_ok=True)
        shutil.rmtree(source_hls, ignore_errors=True)
        if video_id is not None:
            shutil.rmtree(settings.UPLOAD_FOLDER / "hls" / str(video_id), ignore_errors=True)


@pytest.mark.asyncio
async def test_import_rejects_missing_download_file(client):
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo
    from sqlalchemy import delete

    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    source_url = "https://scraper-test.invalid/missing-file"

    async with AsyncSessionLocal() as db:
        scraped = ScrapedVideoInfo(
            source_url=source_url,
            title="Missing video",
            local_filename="scraper_missing_file.mp4",
            download_status="done",
        )
        db.add(scraped)
        await db.commit()
        await db.refresh(scraped)
        scraped_id = scraped.id

    try:
        response = await client.post(
            f"/api/admin/scraped/{scraped_id}/import", json={}, headers=headers
        )
        assert response.status_code == 409
        assert "下载文件不存在" in response.json()["detail"]
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(ScrapedVideoInfo).where(ScrapedVideoInfo.id == scraped_id)
            )
            await db.commit()


@pytest.mark.asyncio
async def test_batch_delete_cleans_pending_files_and_preserves_published_video(client):
    import shutil
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo
    from sqlalchemy import delete

    token = await _register_login(client, ADMIN)
    await _make_admin(ADMIN)
    headers = {"Authorization": f"Bearer {token}"}
    names = {
        "pending_video": f"scraper_pending_{ADMIN}.mp4",
        "pending_cover": f"scraper_pending_{ADMIN}.jpg",
        "published_video": f"scraper_published_{ADMIN}.mp4",
        "published_cover": f"scraper_published_{ADMIN}.jpg",
        "active_video": f"scraper_active_{ADMIN}.mp4",
    }
    paths = {key: settings.UPLOAD_FOLDER / name for key, name in names.items()}
    for path in paths.values():
        path.write_bytes(b"artifact")

    async with AsyncSessionLocal() as db:
        records = [
            ScrapedVideoInfo(
                source_url=f"https://scraper-test.invalid/{ADMIN}/pending",
                local_filename=names["pending_video"],
                cover_url=names["pending_cover"],
                download_status="done",
            ),
            ScrapedVideoInfo(
                source_url=f"https://scraper-test.invalid/{ADMIN}/published",
                local_filename=names["published_video"],
                cover_url=names["published_cover"],
                download_status="done",
                status="published",
            ),
            ScrapedVideoInfo(
                source_url=f"https://scraper-test.invalid/{ADMIN}/active",
                local_filename=names["active_video"],
                download_status="downloading",
            ),
        ]
        db.add_all(records)
        await db.commit()
        for record in records:
            await db.refresh(record)
        pending_id, published_id, active_id = (record.id for record in records)

    hls_dirs = [
        settings.UPLOAD_FOLDER / "hls" / str(scraped_id)
        for scraped_id in (pending_id, published_id, active_id)
    ]
    for directory in hls_dirs:
        directory.mkdir(parents=True)
        (directory / "index.m3u8").write_text("#EXTM3U\n")

    try:
        blocked = await client.post(
            "/api/admin/scraped/batch-delete",
            json={"video_ids": [pending_id, published_id, active_id]},
            headers=headers,
        )
        assert blocked.status_code == 409
        assert all(path.exists() for path in paths.values())

        response = await client.post(
            "/api/admin/scraped/batch-delete",
            json={"video_ids": [pending_id, published_id]},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["success_count"] == 2
        assert not paths["pending_video"].exists()
        assert not paths["pending_cover"].exists()
        assert paths["published_video"].exists()
        assert paths["published_cover"].exists()
        assert not hls_dirs[0].exists()
        assert not hls_dirs[1].exists()

        single_blocked = await client.delete(
            f"/api/admin/scraped/{active_id}", headers=headers
        )
        assert single_blocked.status_code == 409
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(ScrapedVideoInfo).where(
                    ScrapedVideoInfo.id.in_([pending_id, published_id, active_id])
                )
            )
            await db.commit()
        for path in paths.values():
            path.unlink(missing_ok=True)
        for directory in hls_dirs:
            shutil.rmtree(directory, ignore_errors=True)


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


# ── hsex.icu 站点规则 ──

def test_is_hsex_url():
    from app.routes.video.helpers import _is_hsex_url
    assert _is_hsex_url("https://hsex.icu/video-1236111.htm")
    assert _is_hsex_url("https://www.hsex.icu/video/1")
    assert not _is_hsex_url("https://example.com/video-123.htm")


def test_extract_hsex_prefers_ytdlp_and_returns_hls(monkeypatch):
    from app.routes.video import helpers

    called = {}

    def fake_ytdlp(url, format_str="", extractor_args=None):
        called["url"] = url
        return ("测试标题", "https://img.example/t.jpg", 120,
                "https://cdn.example/hls/1/index.m3u8",
                {"Referer": url, "User-Agent": "UA"}, True, "640x360")

    monkeypatch.setattr(helpers, "_ydlp_extract", fake_ytdlp)
    _u = "https://hsex.icu/video-1.htm"
    res = helpers._extract_hsex(_u)
    assert called["url"] == _u
    assert res[5] is True  # is_m3u8
    assert res[3].endswith(".m3u8")
    assert res[6] == "640x360"


def test_extract_hsex_falls_back_to_page_parse(monkeypatch):
    from app.routes.video import helpers

    def fake_ytdlp(url, format_str="", extractor_args=None):
        raise ValueError("no formats")

    monkeypatch.setattr(helpers, "_ydlp_extract", fake_ytdlp)

    html = """
    <html><head>
      <meta property="og:title" content="页面标题">
      <meta property="og:image" content="https://img.example/c.jpg">
      <script>var player="https://cdn.example/hls/9/index.m3u8?x=1";</script>
    </head><body>
      <video poster="https://img.example/p.jpg"><source src="https://cdn.example/hls/9/index.m3u8"></video>
    </body></html>
    """

    async def fake_fetch(url, **kwargs):
        return html.encode("utf-8"), "text/html", url

    monkeypatch.setattr(helpers, "_fetch_public_bytes", fake_fetch)
    res = helpers._extract_hsex("https://hsex.icu/video-9.htm")
    assert res[0] == "页面标题"
    assert res[5] is True
    assert "cdn.example/hls/9/index.m3u8" in res[3]


@pytest.mark.asyncio
async def test_scrape_routes_hsex_to_adapter(client, monkeypatch):
    """POST /api/admin/scrape 对 hsex.icu 走 _extract_hsex（而非 yt-dlp 直连）。"""
    from app.routes.admin import scraper as scraper_mod

    # 注册管理员
    await client.post("/api/auth/register",
                     json={"username": "testuser_hsexadmin",
                           "email": "hsexadmin@example.com",
                           "password": "secret123"})
    lr = await client.post("/api/auth/login",
                          json={"username": "testuser_hsexadmin",
                                "password": "secret123"})
    token = lr.json()["access_token"]
    from app.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select
    async with AsyncSessionLocal() as db:
        u = (await db.execute(select(User).where(User.username == "testuser_hsexadmin"))).scalar_one()
        u.role = "admin"
        await db.commit()

    called = {}

    def fake_extract(url):
        called["url"] = url
        return ("hsex标题", "https://img/t.jpg", 60,
                "https://cdn.example/hls/1/index.m3u8",
                {"Referer": url, "User-Agent": "UA"}, True, "640x360")

    monkeypatch.setattr(scraper_mod, "_extract_source_with_retry", fake_extract)
    monkeypatch.setattr(scraper_mod, "_validate_public_http_url",
                      lambda url: asyncio.sleep(0, result=(True, "")))
    hsex_url = f"https://hsex.icu/video-{uuid.uuid4().int}"

    res = await client.post("/api/admin/scrape", json={"url": hsex_url},
                           headers={"Authorization": f"Bearer {token}"})
    # 关键：hsex 必须走 _extract_hsex，而不是 yt-dlp
    assert called.get("url") == hsex_url, called
    assert res.status_code in (200, 500)  # 500 也说明已进入适配器（下游 CDN 无效）


# ── 直连：未配置代理时不回退 env 代理、yt-dlp 显式 proxy=None ──

def test_yt_proxy_only_uses_explicit_scrper_proxy(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "")
    assert settings.YT_PROXY is None  # 未配置 -> None（直连），不再用 env 代理
    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "http://proxy:3128")
    assert settings.YT_PROXY == "http://proxy:3128"


def test_ytdlp_extract_passes_proxy_none_when_unconfigured(monkeypatch):
    """YT_PROXY 未配置时，yt-dlp 不设 proxy 键，让它自动读取系统环境变量（HTTPS_PROXY 等）。
    配置了 SCRAPER_EGRESS_PROXY 时，才显式写入 proxy 键覆盖系统代理。"""
    import asyncio
    from app.routes.video import helpers

    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def extract_info(self, url, download=False):
            return {
                "title": "t", "duration": 10,
                "formats": [{"url": "https://cdn/x.mp4", "ext": "mp4",
                             "vcodec": "avc1", "http_headers": {}},
                            {"url": "https://cdn/x.m3u8", "ext": "m3u8",
                             "protocol": "m3u8", "vcodec": "avc1",
                             "http_headers": {}}],
            }

    import yt_dlp
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)

    # 未配置时：ydl_opts 里不应有 proxy 键（让 yt-dlp 自行读取系统环境变量）
    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "")
    captured.clear()
    helpers._ydlp_extract("https://example.com/video/1", "", None)
    assert "proxy" not in captured, f"未配置代理时不应写入 proxy 键，实际: {captured.get('proxy')!r}"

    # 配置了代理时：ydl_opts 里应写入对应的代理地址
    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "http://proxy:3128")
    captured.clear()
    helpers._ydlp_extract("https://example.com/video/1", "", None)
    assert captured.get("proxy") == "http://proxy:3128"


# ── 下载重试 ──

def test_download_ytdlp_retries_then_succeeds(monkeypatch, tmp_path):
    import yt_dlp
    from app.routes.admin import scraper as S

    calls = {"n": 0}

    class FakeYDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def download(self, urls):
            calls["n"] += 1
            if calls["n"] < 3:
                raise Exception("proxy dropped")
            (tmp_path / "v.mp4").write_bytes(b"fakevideo")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(S, "_DOWNLOAD_RETRIES", 5)
    out = S._download_ytdlp("http://x/v.mp4", tmp_path / "v.mp4", {}, 1000)
    assert calls["n"] == 3
    assert out.exists() and out.stat().st_size > 0


def test_download_ytdlp_exhausts_retries(monkeypatch, tmp_path):
    import yt_dlp
    from app.routes.admin import scraper as S

    calls = {"n": 0}

    class FakeYDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def download(self, urls):
            calls["n"] += 1
            raise Exception("always fail")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(S, "_DOWNLOAD_RETRIES", 3)
    with pytest.raises(Exception):
        S._download_ytdlp("http://x/v.mp4", tmp_path / "v.mp4", {}, 1000)
    assert calls["n"] == 3


def test_download_ytdlp_no_retry_on_hard_network_unreachable(monkeypatch, tmp_path):
    import yt_dlp
    from app.routes.admin import scraper as S

    calls = {"n": 0}

    class FakeYDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def download(self, urls):
            calls["n"] += 1
            raise Exception("Unable to download webpage: ... [Errno 101] Network is unreachable")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(S, "_DOWNLOAD_RETRIES", 3)
    with pytest.raises(Exception) as ei:
        S._download_ytdlp("http://x/v.mp4", tmp_path / "v.mp4", {}, 1000)
    assert calls["n"] == 1, "hard network error should not retry"
    assert "Network is unreachable" in str(ei.value)


def test_download_ytdlp_retries_on_transient_error(monkeypatch, tmp_path):
    import yt_dlp
    from app.routes.admin import scraper as S

    calls = {"n": 0}

    class FakeYDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def download(self, urls):
            calls["n"] += 1
            if calls["n"] < 2:
                raise Exception("RemoteDisconnected: connection reset")  # transient
            (tmp_path / "v.mp4").write_bytes(b"ok")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(S, "_DOWNLOAD_RETRIES", 3)
    out = S._download_ytdlp("http://x/v.mp4", tmp_path / "v.mp4", {}, 1000)
    assert calls["n"] == 2
    assert out.exists()


@pytest.mark.asyncio
async def test_ssrf_error_includes_offending_address(monkeypatch):
    from app.routes.video.helpers import _validate_public_http_url

    # 局部/保留 IP 应被拒绝，并在提示中包含具体地址
    ok, reason = await _validate_public_http_url("http://192.168.1.50/video/1")
    assert not ok
    assert "192.168.1.50" in reason
    assert "SSRF" in reason


# ── _yt_dlp_proxy 行为 ──

def test_yt_dlp_proxy_returns_none_when_unconfigured(monkeypatch):
    """_yt_dlp_proxy() 未配置时返回 None（让 yt-dlp 读取系统环境变量），
    配置了 SCRAPER_EGRESS_PROXY 时返回对应地址。"""
    from app.routes.video.helpers import _yt_dlp_proxy
    from config import settings

    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "")
    assert _yt_dlp_proxy() is None

    monkeypatch.setattr(settings, "SCRAPER_EGRESS_PROXY", "http://proxy.example:3128")
    assert _yt_dlp_proxy() == "http://proxy.example:3128"


# ── /proxy 端点使用 pinned-resolver 防止 DNS 重绑定 ──

@pytest.mark.asyncio
async def test_proxy_endpoint_uses_pinned_resolver(client, monkeypatch):
    """GET /api/admin/proxy 应经 _fetch_public_bytes（pin resolver），
    而不是直接用 _get_session（无 DNS 重绑定防护）。"""
    import importlib
    from app.routes.admin import scraper as scraper_mod

    # 注册管理员
    await client.post("/api/auth/register",
                      json={"username": "testuser_proxyadmin",
                            "email": "proxyadmin@example.com",
                            "password": "secret123"})
    lr = await client.post("/api/auth/login",
                           json={"username": "testuser_proxyadmin",
                                 "password": "secret123"})
    token = lr.json()["access_token"]
    from app.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as db:
        u = (await db.execute(sa_select(User).where(User.username == "testuser_proxyadmin"))).scalar_one()
        u.role = "admin"
        await db.commit()

    fetch_called = {}

    async def fake_fetch(url, *, max_bytes, max_redirects=5, timeout_seconds=30, headers=None):
        fetch_called["url"] = url
        return b"#EXTM3U\nhttps://cdn.example/seg001.ts\n", "application/vnd.apple.mpegurl", url

    monkeypatch.setattr(scraper_mod, "_fetch_public_bytes", fake_fetch)

    target = "https://cdn.example/playlist.m3u8"
    res = await client.get(
        f"/api/admin/proxy?url={target}",
        headers={"Authorization": f"Bearer {token}"},
    )
    # 关键：必须经 _fetch_public_bytes（pin resolver），而非旧的 _get_session
    assert fetch_called.get("url") == target, (
        f"proxy 端点未调用 _fetch_public_bytes，实际调用: {fetch_called}"
    )
    assert res.status_code == 200
    # m3u8 内容应被重写为本地代理路径
    body_text = res.content.decode()
    assert "/api/admin/proxy?url=" in body_text


@pytest.mark.asyncio
async def test_proxy_endpoint_rejects_private_ip(client):
    """GET /api/admin/proxy 对内网地址应返回 400。"""
    await client.post("/api/auth/register",
                      json={"username": "testuser_proxyadmin2",
                            "email": "proxyadmin2@example.com",
                            "password": "secret123"})
    lr = await client.post("/api/auth/login",
                           json={"username": "testuser_proxyadmin2",
                                 "password": "secret123"})
    token = lr.json()["access_token"]
    from app.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as db:
        u = (await db.execute(sa_select(User).where(User.username == "testuser_proxyadmin2"))).scalar_one()
        u.role = "admin"
        await db.commit()

    res = await client.get(
        "/api/admin/proxy?url=http://192.168.1.1/secret.m3u8",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 400
    assert "SSRF" in res.json().get("detail", "")

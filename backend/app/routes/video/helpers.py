"""视频模块共享工具函数（被 routes/video 子模块、admin、tasks 导入）"""

import shutil
import socket
import re, asyncio, json, time, hashlib
from urllib.parse import urljoin, urlparse
from app.logger import logger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, func
from app.models import Video
from config import settings
import aiohttp, aiofiles
import cachetools

# 共享的 aiohttp session，复用连接池
_shared_session: aiohttp.ClientSession | None = None


def _get_session() -> aiohttp.ClientSession:
    global _shared_session
    if _shared_session is None or _shared_session.closed:
        _shared_session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30),
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
    return _shared_session


async def async_close_session():
    global _shared_session
    if _shared_session and not _shared_session.closed:
        await _shared_session.close()
        _shared_session = None


async def paginate(db: AsyncSession, base_stmt, page: int, per_page: int) -> tuple[list, int, int]:
    """分页工具：返回 (items, total, total_pages)。合并 count + data 为一个子查询，减少样板代码。"""
    subq = base_stmt.order_by(None).subquery()
    total = (await db.execute(select(func.count()).select_from(subq))).scalar_one()
    items = (await db.execute(
        base_stmt.offset((page - 1) * per_page).limit(per_page)
    )).scalars().all()
    return items, total, -(-total // per_page)


def get_ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg 未找到，请安装 ffmpeg 并确保其在 PATH 中")
    return exe


def get_ffprobe_exe() -> str:
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe 未找到，请安装 ffmpeg 并确保其在 PATH 中")
    return exe


def _ext(fn):
    return fn.rsplit(".", 1)[-1].lower() if "." in fn else ""


# 音视频/图片魔术字节校验
_VIDEO_MAGIC = [
    lambda d: d[4:8] == b"ftyp" if len(d) > 8 else False,
    lambda d: d[:4] == b"RIFF" and d[8:12] == b"AVI " if len(d) > 12 else False,
    lambda d: d[:4] == b"\x1a\x45\xdf\xa3" if len(d) > 4 else False,
    lambda d: d[:4] == b"0\x26\xb2\x75" if len(d) > 4 else False,
    lambda d: d[:3] == b"FLV" if len(d) > 3 else False,
]
_IMAGE_MAGIC = [
    lambda d: d[:3] == b"\xff\xd8\xff" if len(d) > 3 else False,
    lambda d: d[:4] == b"\x89PNG" if len(d) > 4 else False,
    lambda d: d[:4] in (b"GIF8",) if len(d) > 4 else False,
    lambda d: d[:4] == b"RIFF" and d[8:12] == b"WEBP" if len(d) > 12 else False,
]


def _check_video_magic(data: bytes) -> bool:
    return any(check(data) for check in _VIDEO_MAGIC)


def _check_image_magic(data: bytes) -> bool:
    return any(check(data) for check in _IMAGE_MAGIC)


async def _get_duration(path) -> int:
    try:
        import subprocess as _subprocess, re as _re
        loop = asyncio.get_running_loop()

        def _run():
            r = _subprocess.run(
                [get_ffmpeg_exe(), "-i", str(path)],
                capture_output=True, text=True, timeout=10,
            )
            m = _re.search(r"Duration: (\d+):(\d+):(\d+)", r.stderr)
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            return 0

        return await loop.run_in_executor(None, _run)
    except Exception:
        return 0


def _apply_rotation(width: int, height: int, rotation: float) -> tuple[int, int]:
    """手机竖屏视频常以横屏编码 + rotate=90/-90 元数据存储：旋转 ±90/270 时交换宽高。
    纯函数便于单测。"""
    rot = (rotation or 0) % 360
    if rot in (90, 270):
        return height, width
    return width, height


def _rotation_from_stream(stream: dict) -> float:
    """从 ffprobe 视频流里提取旋转角度：优先容器标签 tags.rotate（手机直拍文件的常见形式），
    其次 side_data_list 的 Display Matrix rotation。纯函数便于单测。"""
    tags = stream.get("tags") or {}
    rotate = tags.get("rotate") or tags.get("rotation")
    if rotate is not None:
        try:
            return float(str(rotate).replace("°", ""))
        except ValueError:
            pass
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return float(sd["rotation"])
            except (TypeError, ValueError):
                pass
    return 0.0


async def _probe_media(path) -> tuple[int, int, int]:
    """ffprobe 一次取齐 (width, height, duration_seconds)；宽高已按旋转元数据修正。
    失败返回 (0, 0, 0)。"""
    import subprocess as _subprocess
    loop = asyncio.get_running_loop()

    def _run():
        r = _subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_streams", "-show_format", str(path)],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return 0, 0, 0
        data = json.loads(r.stdout)
        width = height = 0
        for s in data.get("streams", []):
            if s.get("codec_type") == "video" and s.get("width"):
                width, height = int(s["width"]), int(s["height"])
                width, height = _apply_rotation(
                    width, height, _rotation_from_stream(s))
                break
        try:
            duration = int(float(data.get("format", {}).get("duration") or 0))
        except (TypeError, ValueError):
            duration = 0
        return width, height, duration

    try:
        return await loop.run_in_executor(None, _run)
    except Exception:
        return 0, 0, 0


async def _extract_cover(video_path, cover_filename) -> bool:
    try:
        import subprocess
        loop = asyncio.get_running_loop()

        def _run():
            r = subprocess.run(
                [get_ffmpeg_exe(), "-y", "-i", str(video_path), "-ss", "00:00:01",
                 "-vframes", "1", "-q:v", "2", str(settings.UPLOAD_FOLDER / cover_filename)],
                capture_output=True, timeout=15,
            )
            return r.returncode == 0

        return await loop.run_in_executor(None, _run)
    except Exception:
        return False



async def _delete_video_files(video: Video):
    """删除视频关联的本地文件（跳过外链）"""
    loop = asyncio.get_running_loop()
    for f in [video.filename, video.cover_image]:
        if f and not f.startswith("http"):
            p = settings.UPLOAD_FOLDER / f
            if p.exists():
                await loop.run_in_executor(None, p.unlink)
    hls_dir = settings.UPLOAD_FOLDER / "hls" / str(video.id)
    if hls_dir.exists():
        import shutil
        await loop.run_in_executor(None, shutil.rmtree, hls_dir)


async def _delete_video(db: AsyncSession, video: Video):
    """删除视频：本地文件 + scraped记录 + watch_history + 指纹 + 数据库记录"""
    from sqlalchemy import delete as sa_delete
    from app.models import ScrapedVideoInfo, WatchHistory, Favorite, VideoFingerprint
    await _delete_video_files(video)
    await db.execute(sa_delete(ScrapedVideoInfo).where(ScrapedVideoInfo.video_id == video.id))
    if video.page_url:
        await db.execute(sa_delete(ScrapedVideoInfo).where(ScrapedVideoInfo.source_url == video.page_url))
    await db.execute(sa_delete(WatchHistory).where(WatchHistory.video_id == video.id))
    await db.execute(sa_delete(Favorite).where(Favorite.video_id == video.id))
    await db.execute(sa_delete(VideoFingerprint).where(VideoFingerprint.video_id == video.id))
    await db.delete(video)


def _ydlp_extract(url: str, format_str: str = "", extractor_args: dict | None = None):
    """共享的 yt-dlp 信息提取（同步函数，需在线程池中运行）。
    返回 (title, cover_url, duration, video_url, http_headers, is_m3u8, resolution) 元组；
    resolution 形如 "1920x1080"，无法获取时为 None。
    """
    import yt_dlp
    ydl_opts = {
        "quiet": True, "no_warnings": True, "skip_download": True,
        "noplaylist": True, "socket_timeout": 20,
    }
    if format_str:
        ydl_opts["format"] = format_str
    if extractor_args:
        ydl_opts["extractor_args"] = extractor_args
    if settings.YT_PROXY:
        ydl_opts["proxy"] = settings.YT_PROXY
    if settings.YT_COOKIES_FILE:
        ydl_opts["cookiefile"] = settings.YT_COOKIES_FILE

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    title = re.sub(r"\s*\(\d+\)$", "", info.get("title", "") or "").strip() or "Untitled"
    cover_url = info.get("thumbnail", "")
    duration = int(info.get("duration") or 0)
    fmts = info.get("formats", [])
    m3u8 = [f for f in fmts if f.get("protocol") in ("m3u8", "m3u8_native") and f.get("url") and f.get("vcodec") != "none"]
    direct = [f for f in fmts if f.get("url") and f.get("vcodec") not in (None, "none")]

    best = (max(m3u8, key=lambda f: (f.get("height") or 0, f.get("tbr") or 0)) if m3u8
            else max(direct, key=lambda f: (f.get("height") or 0, f.get("tbr") or 0)) if direct
            else {})
    video_url = best.get("url") or info.get("url", "")
    if video_url.endswith(".m3u") and not video_url.endswith(".m3u8"):
        video_url += "8"

    width = best.get("width")
    height = best.get("height")
    resolution = f"{width}x{height}" if width and height else None

    http_headers = _sanitize_http_headers(best.get("http_headers") or {})
    if url not in http_headers.get("Referer", ""):
        http_headers["Referer"] = url

    return title, cover_url, duration, video_url, http_headers, bool(m3u8), resolution


def _extract_91pn(url: str) -> tuple[str, str, int, str, dict, bool, str | None]:
    """91pn.com 页面适配器：页面内嵌公开 HLS 地址。"""
    import html
    import httpx

    parsed = urlparse(url)
    if parsed.hostname != "91pn.com" and not (parsed.hostname or "").endswith(".91pn.com"):
        raise ValueError("不是 91pn.com 页面")

    response = httpx.get(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml",
            "Referer": f"{parsed.scheme}://{parsed.netloc}/",
        },
        timeout=30,
        follow_redirects=True,
    )
    response.raise_for_status()
    page = html.unescape(response.text).replace("\\/", "/").replace("\\\\", "")

    def meta_content(property_name: str) -> str:
        match = re.search(
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(property_name)}["\'][^>]+content=["\']([^"\']+)["\']',
            page,
            re.I,
        )
        if not match:
            match = re.search(
                rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{re.escape(property_name)}["\']',
                page,
                re.I,
            )
        return match.group(1).strip() if match else ""

    title = meta_content("og:title") or meta_content("twitter:title")
    title = re.sub(r"\s*[-|]\s*(九色\s*)?91PORNY\s*$", "", title).strip() or "Untitled"
    cover_url = meta_content("og:image")

    duration = 0
    duration_match = re.search(r"时长\s*(\d{1,2}):([0-5]\d)", page)
    if not duration_match:
        duration_match = re.search(r"时长[^<>]{0,20}(\d{1,2}):([0-5]\d)", page)
    if duration_match:
        duration = int(duration_match.group(1)) * 60 + int(duration_match.group(2))

    m3u8_matches = re.findall(r'https://[^"\'<>\s\\\\]+\.m3u8(?:[^"\'<>\s\\\\]*)?', page)
    video_url = m3u8_matches[0] if m3u8_matches else ""
    if not video_url:
        raise ValueError("页面未包含可识别的 HLS 地址")

    headers = _sanitize_http_headers({
        "Referer": url,
        "User-Agent": "Mozilla/5.0",
    })
    return title, cover_url, duration, video_url, headers, True, None


def _is_91pn_url(url: str) -> bool:
    hostname = (urlparse(url).hostname or "").lower()
    return hostname == "91pn.com" or hostname.endswith(".91pn.com")


def _ydlp_discover(url: str, limit: int = 50) -> tuple[str, list[dict]]:
    """通用发现列表页面中的视频，不依赖特定网站规则。"""
    import yt_dlp

    limit = max(1, min(limit, 50))
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "noplaylist": False,
        "playlistend": limit,
        "socket_timeout": 20,
    }
    if settings.YT_PROXY:
        ydl_opts["proxy"] = settings.YT_PROXY
    if settings.YT_COOKIES_FILE:
        ydl_opts["cookiefile"] = settings.YT_COOKIES_FILE

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    entries = info.get("entries") or []
    if not entries and info.get("_type") != "playlist":
        entries = [{**info, "webpage_url": info.get("webpage_url") or url}]

    discovered = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        candidate = entry.get("webpage_url") or entry.get("url") or ""
        if not candidate and entry.get("id"):
            continue
        candidate = urljoin(url, candidate)
        if not candidate.startswith(("http://", "https://")):
            continue
        title = (entry.get("title") or "").strip() or "Untitled"
        thumbnail = entry.get("thumbnail")
        if not thumbnail and entry.get("thumbnails"):
            thumbnail = entry["thumbnails"][0].get("url")
        discovered.append({
            "url": candidate,
            "title": title,
            "duration": int(entry.get("duration") or 0),
            "thumbnail": thumbnail,
        })
        if len(discovered) >= limit:
            break

    list_title = (info.get("title") or "").strip()
    return list_title or "视频列表", discovered


# 入库/返回前端前只保留这几种请求头，剥离 Cookie/Authorization 等敏感信息
_SAFE_HEADER_KEYS = {"referer", "user-agent", "origin"}


def _sanitize_http_headers(headers: dict) -> dict:
    """只保留 Referer/User-Agent/Origin，丢弃 Cookie、Authorization 等凭证类请求头"""
    return {k: v for k, v in (headers or {}).items()
            if k.lower() in _SAFE_HEADER_KEYS and isinstance(v, str)}


import ipaddress

BLOCKED = re.compile(
    r"^(localhost|127\.|10\.|172\.(1[6-9]|2\d|3[01])\.|192\.168\.|169\.254\.|0\.0\.0\.0|\[::\]|::1|fc[0-9a-f]{2}:|fd[0-9a-f]{2}:)",
    re.I,
)

def _is_private_ip(hostname: str) -> bool:
    """用 ipaddress 模块二次校验，防止十六进制/十进制 IP 绕过正则"""
    try:
        ip = ipaddress.ip_address(hostname)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified
    except ValueError:
        return False


async def _resolve_public_only(hostname: str) -> bool:
    """DNS 解析后逐一校验 IP，全部为公网地址才放行（防 DNS 重绑定指向内网）"""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            hostname, None, type=socket.SOCK_STREAM)
    except Exception:
        return False
    ips = {info[4][0] for info in infos}
    if not ips:
        return False
    for ip in ips:
        try:
            addr = ipaddress.ip_address(ip.split("%", 1)[0])
        except ValueError:
            return False
        if (addr.is_private or addr.is_loopback or addr.is_link_local
                or addr.is_reserved or addr.is_unspecified or addr.is_multicast):
            return False
    return True


async def _validate_public_http_url(url: str) -> tuple[bool, str]:
    """校验用户提交的 URL：仅允许 http/https、hostname 存在、DNS 解析全部为公网 IP。
    返回 (是否通过, 失败原因)。用于抓取/封面下载/代理等所有外发请求入口的 SSRF 防护。"""
    if not url:
        return False, "URL 不能为空"
    try:
        parsed = urlparse(url)
    except ValueError:
        return False, "URL 格式无效"
    if parsed.scheme not in ("http", "https"):
        return False, f"不支持的协议: {parsed.scheme or '(空)'}，仅允许 http/https"
    if not parsed.hostname:
        return False, "URL 缺少主机名"
    if not await _resolve_public_only(parsed.hostname):
        return False, "目标地址解析到内网/保留 IP，已拒绝（SSRF 防护）"
    return True, ""


# ── /proxy 域名白名单 ──
# 入口域名：来自 DB 中 Video.source_url，60s 刷新
_allowed_hosts: set[str] = set()
_allowed_hosts_at: float = 0.0
_ALLOWED_HOSTS_TTL = 60.0

# 分段域名：白名单清单文件中引用的 CDN 域名（如 m3u8 内的分片域名），1h TTL
_segment_hosts = cachetools.TTLCache(maxsize=2000, ttl=3600)


async def _get_allowed_hosts(db: AsyncSession) -> set[str]:
    global _allowed_hosts, _allowed_hosts_at
    now = time.monotonic()
    if now - _allowed_hosts_at > _ALLOWED_HOSTS_TTL:
        try:
            # 白名单数据源：管理端抓取清单的源 URL（Video.source_url 已无写入方）
            from app.models import ScrapedVideoInfo
            rows = (await db.execute(
                select(ScrapedVideoInfo.source_url).where(ScrapedVideoInfo.source_url.isnot(None))
            )).scalars().all()
            hosts = set()
            for u in rows:
                try:
                    h = urlparse(u).hostname
                    if h:
                        hosts.add(h.lower().rstrip("."))
                except Exception:
                    continue
            _allowed_hosts = hosts
            _allowed_hosts_at = now
        except Exception as e:
            logger.warning("allowed_hosts_refresh_failed", error=str(e))
    return _allowed_hosts


def _is_allowed_proxy_host(host: str) -> bool:
    """域名是否在白名单（入口域名或清单内引用的分段域名）内"""
    if host in _allowed_hosts or host in _segment_hosts:
        return True
    # 子域名场景：cdn.example.com 允许 example.com 白名单通过
    return any(host == h or host.endswith("." + h) for h in _allowed_hosts)

# 未登录用户播放量去重：{(ip, video_id): timestamp}，1 小时 TTL，自动淘汰
_ip_view_cache = cachetools.TTLCache(maxsize=10000, ttl=3600)

# 上传防重复：{(user_id, content_hash): timestamp}，5 分钟 TTL，自动淘汰
_upload_cache = cachetools.TTLCache(maxsize=5000, ttl=300)

# 远程封面图本地缓存：{url_hash: 本地文件名}，24h 过期
_cover_disk_cache = cachetools.TTLCache(maxsize=2000, ttl=86400)


async def _cache_remote_cover(cover_url: str, referer: str) -> str:
    """首次下载远端封面到本地，后续直接返回本地路径避免重复下载"""
    cache_key = cover_url.split("?")[0]
    if cache_key in _cover_disk_cache:
        cached = _cover_disk_cache[cache_key]
        if (settings.UPLOAD_FOLDER / cached).exists():
            return cached
    try:
        ext = cache_key.rsplit(".", 1)[-1].lower()
        if ext not in ("jpg", "jpeg", "png", "webp"):
            ext = "jpg"
        fname = f"cached_cover_{hashlib.md5(cache_key.encode()).hexdigest()}.{ext}"
        fpath = settings.UPLOAD_FOLDER / fname
        if fpath.exists():
            _cover_disk_cache[cache_key] = fname
            return fname
        async with _get_session().get(cover_url,
                headers={"User-Agent": "Mozilla/5.0", "Referer": referer},
                ssl=False, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status >= 400:
                return cover_url
            content = await r.read()
        async with aiofiles.open(fpath, "wb") as f:
            await f.write(content)
        _cover_disk_cache[cache_key] = fname
        return fname
    except Exception:
        return cover_url

"""视频模块共享工具函数（被 routes/video 子模块、admin、tasks 导入）"""

import shutil
import socket
import re, asyncio, json, time, hashlib
from urllib.parse import urljoin, urlparse, unquote
from app.logger import logger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, func
from app.models import Video
from config import settings
import aiohttp, aiofiles
import cachetools
from app.storage import (
    release_storage_reservation,
    reserve_storage,
)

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
    """从视频抽取第一帧生成封面。返回 True 仅当目标文件确实存在且非空。

    注意：部分容器（如已被 -c copy 截断/时长或起始时间戳异常的 mp4）会让 ffmpeg
    以 returncode == 0 结束但不写出任何文件；必须校验文件存在，不能只看退出码。
    """
    import subprocess
    loop = asyncio.get_running_loop()

    def _run():
        out = settings.UPLOAD_FOLDER / cover_filename
        # 依次尝试“跳过 1 秒”“从 0 取第一帧”，最后回退为无 -ss 的第一帧：
        # 只有存在可解码帧时才会真正生成输出文件。
        seeks = ["-ss", "00:00:01", "-i", str(video_path),
                 "-frames:v", "1", "-q:v", "2", str(out)]
        fallbacks = [
            ["-i", str(video_path), "-ss", "00:00:01", "-frames:v", "1",
             "-q:v", "2", str(out)],
            ["-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(out)],
        ]
        for cmd in [seeks, *fallbacks]:
            try:
                r = subprocess.run(
                    [get_ffmpeg_exe(), "-y", *cmd],
                    capture_output=True, timeout=30,
                )
            except Exception:
                return False
            if r.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                return True
        out.unlink(missing_ok=True)
        return False

    return await loop.run_in_executor(None, _run)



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
    _require_scraper_egress_proxy()
    ydl_opts = {
        "quiet": True, "no_warnings": True, "skip_download": True,
        "noplaylist": True, "socket_timeout": 20,
    }
    if format_str:
        ydl_opts["format"] = format_str
    if extractor_args:
        ydl_opts["extractor_args"] = extractor_args
    # 显式传 proxy（None/未配置 -> "" -> yt-dlp __noproxy__ 直连，覆盖 env 代理回退）
    ydl_opts["proxy"] = _yt_dlp_proxy()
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

    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if "91porn" in hostname:
        page_bytes, _, _ = asyncio.run(_fetch_public_bytes(
            url,
            max_bytes=5 * 1024 * 1024,
            max_redirects=5,
            timeout_seconds=30,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html", "Referer": url},
        ))
        page = page_bytes.decode("utf-8", errors="replace")
        m = re.search(r'strencode2\("([^"]+)"\)', page)
        if not m:
            raise ValueError("页面未包含可识别的视频地址")
        decoded = unquote(m.group(1))
        vm = re.search(r"src=['\"]([^'\"]+)['\"]", decoded)
        if not vm:
            raise ValueError("页面未包含可识别的视频地址")
        video_url = vm.group(1)
        title_m = re.search(r"<h4[^>]*class=\"login_register_header\"[^>]*>\s*(.*?)\s*</h4>", page, re.S)
        title = re.sub(r"<[^>]+>", "", title_m.group(1)).strip() if title_m else "Untitled"
        cover_m = re.search(r'poster="([^"]+)"', page)
        cover_url = cover_m.group(1) if cover_m else ""
        dur_m = re.search(r"var\s+videoDuration\s*=\s*(\d+)", page)
        duration = int(dur_m.group(1)) if dur_m else 0
        headers = _sanitize_http_headers({"Referer": url, "User-Agent": "Mozilla/5.0"})
        return title, cover_url, duration, video_url, headers, False, None

    if "91pn" not in hostname:
        raise ValueError("不是 91pn 页面")

    page_bytes, _, _ = asyncio.run(_fetch_public_bytes(
        url,
        max_bytes=5 * 1024 * 1024,
        max_redirects=5,
        timeout_seconds=30,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml",
            "Referer": f"{parsed.scheme}://{parsed.netloc}/",
        },
    ))
    page = html.unescape(page_bytes.decode("utf-8", errors="replace")).replace("\\/", "/").replace("\\\\", "")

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


class ScraperEgressPolicyError(RuntimeError):
    pass


def _require_scraper_egress_proxy() -> None:
    """抓取出站策略占位（保留调用点）。

    历史上生产环境强制要求 SCRAPER_EGRESS_PROXY；现支持生产直连（不配置代理即直连）。
    如需强制走代理，可在生产环境配置 SCRAPER_EGRESS_PROXY（YT_PROXY 优先使用它）。
    注意：SSRF 拦截由各请求的 _validate_public_http_url 独立完成，
    代理不是防 SSRF 的唯一手段。
    """
    return


def _is_91pn_url(url: str) -> bool:
    hostname = (urlparse(url).hostname or "").lower()
    return "91pn" in hostname or "91porn" in hostname


def _yt_dlp_proxy() -> str:
    """yt-dlp 的 proxy 参数：未配置抓取代理时返回 ""（yt-dlp 映射为 __noproxy__ 直连）。

    必须显式传 ""（而不是 None）：None 会让 yt-dlp 回退读取 HTTPS/HTTP_PROXY 环境变量，
    导致误用环境代理。
    """
    return settings.YT_PROXY or ""
    hostname = (urlparse(url).hostname or "").lower()
    return "91pn" in hostname or "91porn" in hostname


def _is_hsex_url(url: str) -> bool:
    hostname = (urlparse(url).hostname or "").lower()
    return "hsex.icu" in hostname or hostname.endswith(".hsex.icu")


def _extract_hsex(url: str) -> tuple[str, str, int, str, dict, bool, str | None]:
    """hsex.icu 站点规则：优先 yt-dlp（可解析页面内嵌 HLS），失败时解析页面 HTML 找视频地址。

    返回元组同 _ydlp_extract：(title, cover_url, duration, video_url, headers, is_m3u8, resolution)。
    """
    # 1) 优先 yt-dlp（本站点通常由 HTML5MediaEmbed 解析出 HLS/直链，Headers 完整）
    try:
        result = _ydlp_extract(url, "", None)
        if result and result[3]:
            return result
    except Exception:
        pass

    # 2) 回退：抓取页面 HTML，解析 m3u8/mp4 或 <video><source>
    parsed = urlparse(url)
    page_bytes, _, _ = asyncio.run(_fetch_public_bytes(
        url,
        max_bytes=5 * 1024 * 1024,
        max_redirects=5,
        timeout_seconds=30,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "Chrome/139.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Referer": url,
        },
    ))
    page = page_bytes.decode("utf-8", errors="replace").replace("\\/", "/").replace("\\\\", "")

    def meta_content(property_name: str) -> str:
        m = re.search(
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(property_name)}["\'][^>]+content=["\']([^"\']+)["\']',
            page, re.I)
        if not m:
            m = re.search(
                rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{re.escape(property_name)}["\']',
                page, re.I)
        return m.group(1).strip() if m else ""

    title = meta_content("og:title") or meta_content("twitter:title") or "Untitled"
    cover_url = meta_content("og:image")
    if not cover_url:
        m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
                      page, re.I)
        cover_url = m.group(1) if m else ""

    # 时长（页内常见 "时长 xx:xx"）
    duration = 0
    dm = re.search(r"时长\s*(\d{1,2}):([0-5]\d)", page)
    if not dm:
        dm = re.search(r"(\d{1,2}):([0-5]\d)\s*(?:秒|分钟|时)", page)
    if dm:
        duration = int(dm.group(1)) * 60 + int(dm.group(2))

    # 视频地址：m3u8 优先（本站点为 HLS），其次 mp4，最后 <video>/<source> src
    m3u8s = re.findall(r'https://[^"\'\s\\<>]+?\.m3u8(?:\?[^"\'\s\\<>]*)?', page)
    mp4s = re.findall(r'https://[^"\'\s\\<>]+?\.mp4(?:\?[^"\'\s\\<>]*)?', page)
    if m3u8s:
        video_url = m3u8s[0]
        is_m3u8 = True
    elif mp4s:
        video_url = mp4s[0]
        is_m3u8 = False
    else:
        vm = re.search(r'<video[^>]+src=["\']([^"\']+)["\']', page, re.I) \
            or re.search(r'<source[^>]+src=["\']([^"\']+)["\']', page, re.I)
        if not vm:
            raise ValueError("页面未包含可识别的视频地址")
        video_url = vm.group(1)
        is_m3u8 = video_url.lower().endswith(".m3u8")
        if video_url.startswith("/"):
            video_url = urljoin(url, video_url)

    headers = _sanitize_http_headers({"Referer": url, "User-Agent": "Mozilla/5.0"})
    return title, cover_url, duration, video_url, headers, is_m3u8, None


def _ydlp_discover(url: str, limit: int = 50) -> tuple[str, list[dict]]:
    """通用发现列表页面中的视频，不依赖特定网站规则。"""
    import yt_dlp

    _require_scraper_egress_proxy()
    limit = max(1, min(limit, 50))
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "noplaylist": False,
        "playlistend": limit,
        "socket_timeout": 20,
    }
    # 显式传 proxy（None/未配置 -> "" -> yt-dlp __noproxy__ 直连，覆盖 env 代理回退）
    ydl_opts["proxy"] = _yt_dlp_proxy()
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
    return bool(await _resolve_public_addresses(hostname))


async def _resolve_public_addresses(hostname: str) -> list[tuple[str, int]]:
    """Resolve a hostname once and retain only globally routable addresses."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            hostname, None, type=socket.SOCK_STREAM)
    except Exception:
        return []
    addresses = set()
    for family, _, _, _, sockaddr in infos:
        try:
            addr = ipaddress.ip_address(sockaddr[0].split("%", 1)[0])
        except ValueError:
            return []
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
            family = socket.AF_INET
        if not addr.is_global:
            return []
        addresses.add((str(addr), family))
    return list(addresses)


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
    if parsed.username is not None or parsed.password is not None:
        return False, "URL 不允许包含用户名或密码"
    if not await _resolve_public_addresses(parsed.hostname):
        non_global = await _resolve_non_global_addresses(parsed.hostname)
        detail = f"（{parsed.hostname} -> {', '.join(non_global)}）" if non_global else ""
        return False, (
            f"目标地址解析到内网/保留 IP，已拒绝（SSRF 防护）{detail}"
        )
    return True, ""


async def _resolve_non_global_addresses(hostname: str) -> list[str]:
    """收集解析到的非公网地址（用于错误排查，仅用于提示）。"""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            hostname, None, type=socket.SOCK_STREAM)
    except Exception:
        return []
    bad = []
    for family, _, _, _, sockaddr in infos:
        try:
            addr = ipaddress.ip_address(sockaddr[0].split("%", 1)[0])
        except ValueError:
            bad.append(sockaddr[0])
            continue
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if not addr.is_global:
            bad.append(str(addr))
    # 去重保序
    return list(dict.fromkeys(bad))


class _PinnedResolver(aiohttp.abc.AbstractResolver):
    def __init__(self, hostname: str, addresses: list[tuple[str, int]]):
        self.hostname = hostname.encode("idna").decode("ascii").lower().rstrip(".")
        self.addresses = addresses

    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        if host.encode("idna").decode("ascii").lower().rstrip(".") != self.hostname:
            raise OSError("Unexpected hostname during public URL request")
        return [
            {
                "hostname": host,
                "host": address,
                "port": port,
                "family": address_family,
                "proto": socket.IPPROTO_TCP,
                "flags": socket.AI_NUMERICHOST,
            }
            for address, address_family in self.addresses
        ]

    async def close(self):
        return None


async def _fetch_public_bytes(
    url: str,
    *,
    max_bytes: int,
    max_redirects: int = 5,
    timeout_seconds: int = 30,
    headers: dict[str, str] | None = None,
) -> tuple[bytes, str, str]:
    """Fetch a bounded response while validating and pinning every redirect hop."""
    current_url = url
    for redirect_count in range(max_redirects + 1):
        try:
            parsed = urlparse(current_url)
        except ValueError as exc:
            raise ValueError("URL 格式无效") from exc
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("仅允许带主机名的 HTTP/HTTPS URL")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("URL 不允许包含用户名或密码")
        addresses = await _resolve_public_addresses(parsed.hostname)
        if not addresses:
            raise ValueError("目标地址解析到内网/保留 IP，已拒绝（SSRF 防护）")

        resolver = _PinnedResolver(parsed.hostname, addresses)
        connector = aiohttp.TCPConnector(
            resolver=resolver,
            use_dns_cache=False,
            ssl=True,
        )
        async with aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=timeout_seconds),
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            },
        ) as session:
            async with session.get(
                current_url,
                allow_redirects=False,
                headers=headers,
            ) as response:
                if 300 <= response.status < 400:
                    location = response.headers.get("Location")
                    if not location:
                        raise ValueError("重定向响应缺少目标地址")
                    if redirect_count == max_redirects:
                        raise ValueError("重定向次数超出限制")
                    next_url = urljoin(current_url, location)
                    if parsed.scheme == "https" and urlparse(next_url).scheme != "https":
                        raise ValueError("不允许 HTTPS 请求降级到 HTTP")
                    current_url = next_url
                    continue

                response.raise_for_status()
                body = await response.content.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise ValueError("响应内容超过大小限制")
                return body, response.headers.get("Content-Type", ""), current_url

    raise ValueError("重定向次数超出限制")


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

# 上传防重复：{(user_id, content_hash): marker}，5 分钟 TTL，自动淘汰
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
    reservation_token = None
    try:
        reservation_token = await asyncio.to_thread(
            reserve_storage, settings.MAX_COVER_SIZE
        )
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
            content = await r.content.read(settings.MAX_COVER_SIZE + 1)
        if len(content) > settings.MAX_COVER_SIZE:
            logger.warning("remote_cover_too_large", url=cover_url)
            return cover_url
        async with aiofiles.open(fpath, "wb") as f:
            await f.write(content)
        _cover_disk_cache[cache_key] = fname
        return fname
    except Exception as e:
        logger.warning("remote_cover_cache_failed", url=cover_url, error=str(e))
        return cover_url
    finally:
        if reservation_token:
            try:
                await asyncio.to_thread(
                    release_storage_reservation, reservation_token
                )
            except Exception as e:
                logger.warning(
                    "remote_cover_reservation_release_failed",
                    reservation=reservation_token,
                    error=str(e),
                )

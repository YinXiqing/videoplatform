"""视频模块共享工具函数（被 routes/video 子模块、admin、tasks 导入）"""

import shutil
import socket
import re, asyncio, json, time, hashlib
from urllib.parse import urljoin, urlparse, unquote
from app.logger import logger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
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


# 抓取下载统一使用的格式选择：优先 mp4 直链，其次兼容回退
SCRAPE_FORMAT = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
SCRAPE_EXTRACTOR_ARGS = {"youtube": {"skip": ["dash"]}}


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
    # 配置了显式出站代理时才覆盖；未配置则不设该键，让 yt-dlp 读取系统环境变量
    _proxy = _yt_dlp_proxy()
    if _proxy:
        ydl_opts["proxy"] = _proxy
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
    # 补全 Origin：部分 CDN 校验 Origin 头，取页面 URL 的 scheme+host
    if "Origin" not in http_headers:
        parsed_origin = urlparse(url)
        if parsed_origin.scheme and parsed_origin.hostname:
            http_headers["Origin"] = f"{parsed_origin.scheme}://{parsed_origin.hostname}"

    return title, cover_url, duration, video_url, http_headers, bool(m3u8), resolution


def _parse_91porn_strencode_page(page: str, url: str):
    """老 91porn.com 模板：strencode2 内嵌播放器 + h4 标题 + poster 封面。"""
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


def _parse_91pn_meta_page(page: str, url: str):
    """新 91pn.com/91porny.com 模板：og 元信息 + 页面内嵌 m3u8 地址。"""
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
    if not cover_url:
        cover_m = re.search(r'poster="([^"]+)"', page)
        cover_url = cover_m.group(1) if cover_m else ""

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


def _extract_91pn(url: str) -> tuple[str, str, int, str, dict, bool, str | None]:
    """91pn/91porn 系页面适配器，兼容两套模板：

    - 老 91porn.com 模板：strencode2 内嵌播放器（优先尝试）
    - 新 91pn.com/91porny.com 模板：og 元信息 + 页面内嵌 m3u8（回退）
    """
    import html

    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if "91pn" not in hostname and "91porn" not in hostname:
        raise ValueError("不是 91pn 页面")

    page_bytes = _fetch_scrape_page(url, {
        "User-Agent": "Mozilla/5.0",
        "Accept": "text/html,application/xhtml+xml",
        "Referer": f"{parsed.scheme}://{parsed.netloc}/",
    })
    page = page_bytes.decode("utf-8", errors="replace")

    if "91porn" in hostname:
        try:
            return _parse_91porn_strencode_page(page, url)
        except ValueError as e:
            # 站点模板已更新（如 91porny.com 新模板）：回退到 meta/m3u8 解析
            logger.info("scrape_91porn_strencode_template_miss",
                        url=url[:120], error=str(e))

    unescaped = html.unescape(page).replace("\\/", "/").replace("\\\\", "")
    return _parse_91pn_meta_page(unescaped, url)


def _is_91pn_url(url: str) -> bool:
    hostname = (urlparse(url).hostname or "").lower()
    return "91pn" in hostname or "91porn" in hostname


def _yt_dlp_proxy() -> str | None:
    """yt-dlp 的 proxy 参数值。

    - 配置了 SCRAPER_EGRESS_PROXY → 返回该代理地址，yt-dlp 走显式代理
    - 未配置 → 返回 None，yt-dlp 自动读取系统 HTTPS_PROXY/HTTP_PROXY 环境变量

    调用方应在 SCRAPER_EGRESS_PROXY 有值时才把返回值写入 ydl_opts["proxy"]，
    否则不设该键，让 yt-dlp 走系统代理。
    """
    return settings.YT_PROXY or None


def _scraper_proxy() -> str | None:
    """页面抓取（_fetch_public_bytes / curl_cffi）使用的出口代理：仅显式配置
    SCRAPER_EGRESS_PROXY 时生效。直连不可达的站点（如被墙的源站）需配置它才能抓取。"""
    return settings.YT_PROXY or None


_ANTI_BOT_HINT = "该网站启用了反爬保护（Cloudflare 人机验证），本工具不支持绕过，请更换视频来源"


def _fetch_page_curl_cffi(url: str, headers: dict[str, str]) -> bytes | None:
    """curl_cffi Chrome 指纹模拟抓页（可过多数 Cloudflare 基础验证）。

    手动跟随重定向并逐跳公网校验；返回 None 表示失败（调用方回退/报错）。
    注意：curl_cffi 自行解析 DNS（无法 pin），SSRF 校验为请求前快照校验，
    与 _fetch_public_bytes 走代理路径的取舍相同。
    """
    try:
        from curl_cffi import requests as cfreq
    except ImportError:
        return None
    current = url
    for _hop in range(6):  # 与 _fetch_public_bytes 一致：最多 5 次跳转
        try:
            parsed = urlparse(current)
        except ValueError:
            return None
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        if not _sync_host_is_public(parsed.hostname):
            raise ValueError("目标地址解析到内网/保留 IP，已拒绝（SSRF 防护）")
        try:
            # UA 交给 impersonate 的 Chrome 指纹，保留适配器的 Referer/Accept
            cf_headers = {k: v for k, v in (headers or {}).items()
                          if k.lower() != "user-agent"}
            resp = cfreq.get(
                current,
                impersonate="chrome",
                proxy=_scraper_proxy() or None,
                timeout=30,
                allow_redirects=False,
                headers=cf_headers,
            )
        except Exception as e:
            logger.warning("scrape_page_cf_failed",
                           url=current[:120], error=str(e)[:200])
            return None
        if 300 <= resp.status_code < 400:
            location = resp.headers.get("Location") or resp.headers.get("location")
            if not location:
                return None
            nxt = urljoin(current, location)
            if parsed.scheme == "https" and urlparse(nxt).scheme != "https":
                return None
            current = nxt
            continue
        if resp.status_code >= 400:
            return None
        body = resp.content
        if len(body) > 5 * 1024 * 1024:
            return None
        return body
    return None


def _fetch_scrape_page(url: str, headers: dict[str, str]) -> bytes:
    """适配器共用页面抓取。

    流程：aiohttp（pin resolver + 显式出口代理）→ 失败或遇 Cloudflare 验证时
    用 curl_cffi Chrome 指纹模拟重试 → 仍遇验证页则抛可操作错误
    （与 _friendly_scrape_error 的文案联动）。
    """
    aio_err: Exception | None = None
    body: bytes | None = None
    try:
        body, _ct, _final = asyncio.run(_fetch_public_bytes(
            url,
            max_bytes=5 * 1024 * 1024,
            max_redirects=5,
            timeout_seconds=30,
            headers=headers,
            proxy=_scraper_proxy(),
        ))
    except Exception as e:
        aio_err = e
        logger.info("scrape_page_aiohttp_failed_try_cf",
                    url=url[:120], error=str(e)[:200])
    if body is not None and not _is_cloudflare_challenge(
            body.decode("utf-8", errors="replace")):
        return body

    cf_body = _fetch_page_curl_cffi(url, headers)
    if cf_body is not None:
        cf_text = cf_body.decode("utf-8", errors="replace")
        if _is_cloudflare_challenge(cf_text):
            raise RuntimeError(_ANTI_BOT_HINT)
        return cf_body
    if body is not None:
        # aiohttp 拿到的是 Cloudflare 验证页正文
        raise RuntimeError(_ANTI_BOT_HINT)
    raise aio_err or RuntimeError("页面抓取失败")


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


def _extract_source(url: str):
    """按来源选择适配器：91pn / hsex / 通用 yt-dlp。
    返回 (title, cover_url, duration, video_url, http_headers, is_m3u8, resolution)。
    """
    if _is_91pn_url(url):
        return _extract_91pn(url)
    if _is_hsex_url(url):
        return _extract_hsex(url)
    return _ydlp_extract(url, SCRAPE_FORMAT, SCRAPE_EXTRACTOR_ARGS)


def _extract_source_with_retry(url: str, retries: int = 1):
    """提取视频信息；transient 网络错误重试（默认额外 1 次），
    硬性网络不可达（DNS/路由）立即失败不重试。"""
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return _extract_source(url)
        except Exception as e:  # noqa: BLE001
            last_err = e
            if _is_non_transient_network_error(e) or attempt >= retries:
                raise
            time.sleep(1 + attempt)
    raise last_err or RuntimeError("提取视频信息失败")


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
    page_bytes = _fetch_scrape_page(url, {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "Chrome/139.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Referer": url,
    })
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

    headers = _sanitize_http_headers({
        "Referer": url,
        "User-Agent": "Mozilla/5.0",
        "Origin": f"{urlparse(url).scheme}://{urlparse(url).hostname}",
    })
    return title, cover_url, duration, video_url, headers, is_m3u8, None


# 入库/返回前端前只保留这几种请求头，剥离 Cookie/Authorization 等敏感信息
_SAFE_HEADER_KEYS = {"referer", "user-agent", "origin"}


def _sanitize_http_headers(headers: dict) -> dict:
    """只保留 Referer/User-Agent/Origin，丢弃 Cookie、Authorization 等凭证类请求头"""
    return {k: v for k, v in (headers or {}).items()
            if k.lower() in _SAFE_HEADER_KEYS and isinstance(v, str)}


import ipaddress

# Python 3.11 起把 Teredo (2001::/32) 和文档前缀 (2001:db8::/32) 归入 is_private，
# 但 Teredo 是公网可路由地址，不应被 SSRF 校验拦截。
# 改用显式枚举真正不可路由的 IPv6 范围，而不依赖 is_global/is_private。
_NON_ROUTABLE_V6 = [
    ipaddress.ip_network("fc00::/7"),       # Unique Local Address (ULA)
    ipaddress.ip_network("::1/128"),        # loopback
    ipaddress.ip_network("fe80::/10"),      # link-local
    ipaddress.ip_network("::ffff:0:0/96"), # IPv4-mapped
    ipaddress.ip_network("::/128"),         # unspecified
    ipaddress.ip_network("100::/64"),       # discard (RFC 6666)
    ipaddress.ip_network("2001:db8::/32"), # documentation (RFC 3849)
]


def _is_routable_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断 IP 是否公网可路由（可安全向外发请求）。

    IPv4 直接用 is_global；IPv6 改用显式范围检查，
    避免 Python 3.11+ 把 Teredo (2001::/32) 误归为 private 导致误拦截。
    """
    if isinstance(addr, ipaddress.IPv4Address):
        return addr.is_global
    # IPv6：显式排除不可路由范围，其余视为可路由
    return not any(addr in net for net in _NON_ROUTABLE_V6)


def _sync_host_is_public(hostname: str) -> bool:
    """同步版公网校验：供 yt-dlp 进度回调等非事件循环线程使用。
    解析到的地址全部公网可路由才返回 True。"""
    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except Exception:
        return False
    for family, _, _, _, sockaddr in infos:
        try:
            addr = ipaddress.ip_address(sockaddr[0].split("%", 1)[0])
        except ValueError:
            return False
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if not _is_routable_ip(addr):
            return False
    return True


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
        if not _is_routable_ip(addr):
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
        if not _is_routable_ip(addr):
            bad.append(str(addr))
    # 去重保序
    return list(dict.fromkeys(bad))


class _PinnedResolver(aiohttp.abc.AbstractResolver):
    def __init__(self, hostname: str, addresses: list[tuple[str, int]]):
        self.hostname = hostname.encode("idna").decode("ascii").lower().rstrip(".")
        # 优先 IPv4：当同时有 IPv4/IPv6 时先尝试 IPv4，避免 IPv6 不通导致连接失败
        ipv4 = [(a, f) for a, f in addresses if f == socket.AF_INET]
        ipv6 = [(a, f) for a, f in addresses if f != socket.AF_INET]
        self.addresses = ipv4 + ipv6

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


def _is_cloudflare_challenge(text: str) -> bool:
    """识别 Cloudflare 人机验证页（Just a moment... / 挑战页）"""
    low = text[:4096].lower()
    return ("just a moment" in low
            or ("challenge" in low and ("cloudflare" in low or "__cf" in low)))


async def _fetch_public_bytes(
    url: str,
    *,
    max_bytes: int,
    max_redirects: int = 5,
    timeout_seconds: int = 30,
    headers: dict[str, str] | None = None,
    proxy: str | None = None,
) -> tuple[bytes, str, str]:
    """Fetch a bounded response while validating and pinning every redirect hop.

    proxy: 可选的出口代理地址（如 SCRAPER_EGRESS_PROXY）。直连时用 pinned resolver
    防 DNS 重绑定；走代理时目标 DNS 由代理解析（pin 无法生效），
    但仍逐跳做公网校验 —— 代理是运维显式配置的可信出口，接受此权衡。
    """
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

        if proxy:
            # 走代理：本地不解析目标 DNS，用默认 connector（自定义 resolver 会被
            # aiohttp 用于代理主机导致异常）
            connector = aiohttp.TCPConnector(use_dns_cache=False, ssl=True)
            session_kwargs = {"proxy": proxy}
        else:
            resolver = _PinnedResolver(parsed.hostname, addresses)
            connector = aiohttp.TCPConnector(
                resolver=resolver,
                use_dns_cache=False,
                ssl=True,
            )
            session_kwargs = {}
        async with aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=timeout_seconds),
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            },
            **session_kwargs,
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


# 未登录用户播放量去重：{(ip, video_id): timestamp}，1 小时 TTL，自动淘汰
_ip_view_cache = cachetools.TTLCache(maxsize=10000, ttl=3600)

# 上传防重复：{(user_id, content_hash): marker}，5 分钟 TTL，自动淘汰
_upload_cache = cachetools.TTLCache(maxsize=5000, ttl=300)

# 远程封面图本地缓存：{url_hash: 本地文件名}，24h 过期
_cover_disk_cache = cachetools.TTLCache(maxsize=2000, ttl=86400)


async def _cache_remote_cover(cover_url: str, referer: str) -> str:
    """首次下载远端封面到本地，后续直接返回本地路径避免重复下载。

    下载经 _fetch_public_bytes：公网校验 + pin resolver（防 SSRF/DNS 重绑定），
    失败时回退返回原 URL，由调用方决定如何处理。
    """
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
        content, content_type, _ = await _fetch_public_bytes(
            cover_url,
            max_bytes=settings.MAX_COVER_SIZE,
            timeout_seconds=15,
            headers={"Referer": referer},
            proxy=_scraper_proxy(),
        )
        if not content_type.startswith("image/"):
            logger.warning("remote_cover_bad_content_type", url=cover_url[:200],
                           content_type=content_type)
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

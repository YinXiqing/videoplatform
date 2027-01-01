"""Source discovery adapters used for RSS, sitemap and yt-dlp sources."""

import asyncio
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import aiohttp

from app.routes.video.helpers import _get_session, _ydlp_discover


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid"}]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", urlencode(query), ""))


async def discover_rss(url: str, limit: int = 50) -> list[dict]:
    async with _get_session().get(url, ssl=False, max_redirects=5,
                                  timeout=aiohttp.ClientTimeout(total=30)) as response:
        response.raise_for_status()
        body = await response.content.read(5 * 1024 * 1024)
    root = ET.fromstring(body)
    entries = []
    for item in root.findall(".//item")[:limit]:
        title = item.findtext("title") or ""
        link = item.findtext("link") or ""
        enclosure = item.find("enclosure")
        if not link and enclosure is not None:
            link = enclosure.attrib.get("url") or ""
        if link:
            entries.append({"url": link, "title": title.strip()})
    return entries


async def discover_sitemap(url: str, limit: int = 50) -> list[dict]:
    async with _get_session().get(url, ssl=False, max_redirects=5,
                                  timeout=aiohttp.ClientTimeout(total=30)) as response:
        response.raise_for_status()
        body = await response.content.read(5 * 1024 * 1024)
    root = ET.fromstring(body)
    entries = []
    for loc in root.iter():
        if loc.tag.rsplit("}", 1)[-1] != "loc" or not (loc.text or "").strip():
            continue
        page_url = loc.text.strip()
        entries.append({"url": page_url, "title": page_url})
        if len(entries) >= limit:
            break
    return entries


async def discover_ytdlp(url: str, limit: int = 50) -> tuple[str, list[dict]]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _ydlp_discover, url, limit)


async def discover_source(url: str, adapter: str, limit: int = 50) -> tuple[str, list[dict]]:
    adapter = adapter.lower()
    if adapter == "rss":
        entries = await discover_rss(url, limit)
        return "RSS 来源", entries
    if adapter == "sitemap":
        entries = await discover_sitemap(url, limit)
        return "Sitemap 来源", entries
    title, entries = await discover_ytdlp(url, limit)
    return title, entries

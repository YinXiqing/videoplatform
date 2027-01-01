"""Subscribed scrape sources and incremental discovery."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db, require_admin
from app.models import ScrapedVideoInfo, ScrapeSource, User
from app.routes.admin.scrape_adapters import canonicalize_url, discover_source
from app.routes.video.helpers import _validate_public_http_url


router = APIRouter(tags=["admin"])


class SourceIn(BaseModel):
    name: str
    url: str
    adapter: str = "ytdlp"
    enabled: bool = True
    interval_minutes: int = 60


@router.get("/scrape/sources")
async def list_sources(db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    sources = (await db.execute(select(ScrapeSource).order_by(ScrapeSource.created_at.desc()))).scalars().all()
    return {"sources": [{
        "id": s.id, "name": s.name, "url": s.url, "adapter": s.adapter,
        "enabled": s.enabled, "interval_minutes": s.interval_minutes,
        "cursor": s.cursor, "last_synced_at": s.last_synced_at.isoformat() if s.last_synced_at else None,
        "last_error": s.last_error,
    } for s in sources]}


@router.post("/scrape/sources", status_code=201)
async def create_source(data: SourceIn, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    adapter = data.adapter.lower()
    if adapter not in {"ytdlp", "rss", "sitemap"}:
        raise HTTPException(400, "不支持的适配器")
    ok, reason = await _validate_public_http_url(data.url)
    if not ok:
        raise HTTPException(400, reason)
    if (await db.execute(select(ScrapeSource).where(ScrapeSource.url == data.url.strip()))).scalar_one_or_none():
        raise HTTPException(409, "来源已存在")
    source = ScrapeSource(name=data.name.strip(), url=data.url.strip(), adapter=adapter,
                          enabled=data.enabled, interval_minutes=max(5, min(data.interval_minutes, 10080)))
    db.add(source)
    await db.commit()
    await db.refresh(source)
    return {"id": source.id, "name": source.name, "url": source.url, "adapter": source.adapter}


@router.post("/scrape/sources/{source_id}/sync")
async def sync_source(source_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    source = await db.get(ScrapeSource, source_id)
    if not source:
        raise HTTPException(404)
    ok, reason = await _validate_public_http_url(source.url)
    if not ok:
        source.last_error = reason
        await db.commit()
        raise HTTPException(400, reason)
    try:
        _, entries = await discover_source(source.url, source.adapter)
    except Exception as e:
        source.last_error = str(e)[:1000]
        await db.commit()
        raise HTTPException(502, f"来源发现失败: {str(e)[:300]}")

    created = 0
    seen = set()
    for entry in entries:
        entry_url = canonicalize_url(entry.get("url", ""))
        if not entry_url or entry_url in seen:
            continue
        seen.add(entry_url)
        ok, _ = await _validate_public_http_url(entry_url)
        if not ok:
            continue
        existing = (await db.execute(select(ScrapedVideoInfo).where(
            (ScrapedVideoInfo.canonical_url == entry_url) |
            ((ScrapedVideoInfo.canonical_url.is_(None)) & (ScrapedVideoInfo.source_url == entry_url))
        ))).scalar_one_or_none()
        if existing:
            continue
        db.add(ScrapedVideoInfo(source_url=entry_url, canonical_url=entry_url,
                                source_id=source.id, title=entry.get("title") or "Untitled"))
        created += 1
    source.last_synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    source.last_error = None
    await db.commit()
    return {"created": created, "discovered": len(entries)}

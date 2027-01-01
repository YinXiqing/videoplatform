"""Subscribed scrape sources and incremental discovery."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db, require_admin
from app.models import ScrapedVideoInfo, ScrapeSource, User
from app.routes.admin.scrape_adapters import canonicalize_url, discover_source
from app.routes.video.helpers import (
    ScraperEgressPolicyError,
    _require_scraper_egress_proxy,
    _validate_public_http_url,
)


router = APIRouter(tags=["admin"])


class SourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1)
    adapter: str = "ytdlp"
    enabled: bool = True
    interval_minutes: int = Field(default=60, ge=5, le=10080)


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
    if adapter == "ytdlp":
        try:
            _require_scraper_egress_proxy()
        except ScraperEgressPolicyError as e:
            raise HTTPException(503, str(e)) from e
    name = data.name.strip()
    url = data.url.strip()
    if not name or not url:
        raise HTTPException(400, "来源名称和 URL 不能为空")
    ok, reason = await _validate_public_http_url(url)
    if not ok:
        raise HTTPException(400, reason)
    if (await db.execute(select(ScrapeSource).where(ScrapeSource.url == url))).scalar_one_or_none():
        raise HTTPException(409, "来源已存在")
    source = ScrapeSource(
        name=name,
        url=url,
        adapter=adapter,
        enabled=data.enabled,
        interval_minutes=data.interval_minutes,
    )
    db.add(source)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        duplicate = (await db.execute(
            select(ScrapeSource.id).where(ScrapeSource.url == url)
        )).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(409, "来源已存在") from e
        raise
    await db.refresh(source)
    return {"id": source.id, "name": source.name, "url": source.url, "adapter": source.adapter}


@router.put("/scrape/sources/{source_id}")
async def update_source(
    source_id: int,
    data: SourceIn,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    source = (await db.execute(
        select(ScrapeSource)
        .where(ScrapeSource.id == source_id)
        .with_for_update()
    )).scalar_one_or_none()
    if not source:
        raise HTTPException(404)
    name = data.name.strip()
    url = data.url.strip()
    adapter = data.adapter.lower()
    if not name or not url:
        raise HTTPException(400, "来源名称和 URL 不能为空")
    if adapter not in {"ytdlp", "rss", "sitemap"}:
        raise HTTPException(400, "不支持的适配器")
    if adapter == "ytdlp":
        try:
            _require_scraper_egress_proxy()
        except ScraperEgressPolicyError as e:
            raise HTTPException(503, str(e)) from e
    ok, reason = await _validate_public_http_url(url)
    if not ok:
        raise HTTPException(400, reason)
    duplicate = (await db.execute(
        select(ScrapeSource.id).where(
            ScrapeSource.url == url,
            ScrapeSource.id != source_id,
        )
    )).scalar_one_or_none()
    if duplicate:
        raise HTTPException(409, "来源已存在")

    source.name = name
    source.url = url
    source.adapter = adapter
    source.enabled = data.enabled
    source.interval_minutes = data.interval_minutes
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        duplicate = (await db.execute(
            select(ScrapeSource.id).where(
                ScrapeSource.url == url,
                ScrapeSource.id != source_id,
            )
        )).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(409, "来源已存在") from e
        raise
    return {
        "id": source.id,
        "name": source.name,
        "url": source.url,
        "adapter": source.adapter,
        "enabled": source.enabled,
        "interval_minutes": source.interval_minutes,
    }


@router.delete("/scrape/sources/{source_id}")
async def delete_source(
    source_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    source = (await db.execute(
        select(ScrapeSource)
        .where(ScrapeSource.id == source_id)
        .with_for_update()
    )).scalar_one_or_none()
    if not source:
        raise HTTPException(404)
    await db.delete(source)
    await db.commit()
    return {"message": "来源已删除"}


@router.post("/scrape/sources/{source_id}/sync")
async def sync_source(source_id: int, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    source = await db.get(ScrapeSource, source_id)
    if not source:
        raise HTTPException(404)
    if source.adapter == "ytdlp":
        try:
            _require_scraper_egress_proxy()
        except ScraperEgressPolicyError as e:
            source.last_error = str(e)[:1000]
            await db.commit()
            raise HTTPException(503, str(e)) from e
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
        try:
            async with db.begin_nested():
                db.add(ScrapedVideoInfo(
                    source_url=entry_url,
                    canonical_url=entry_url,
                    source_id=source.id,
                    title=entry.get("title") or "Untitled",
                ))
                await db.flush()
            created += 1
        except IntegrityError:
            existing = (await db.execute(
                select(ScrapedVideoInfo.id).where(
                    ScrapedVideoInfo.canonical_url == entry_url
                )
            )).scalar_one_or_none()
            if existing is None:
                raise
    source.last_synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    source.last_error = None
    await db.commit()
    return {"created": created, "discovered": len(entries)}

import pytest
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal
from app.models import ScrapedVideoInfo, ScrapeSource, User


async def _admin_token(client, username):
    payload = {
        "username": username,
        "email": f"{username}@example.com",
        "password": "secret123",
    }
    response = await client.post("/api/auth/register", json=payload)
    assert response.status_code == 201, response.text
    async with AsyncSessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.username == username))
        ).scalar_one()
        user.role = "admin"
        await db.commit()
    response = await client.post(
        "/api/auth/login",
        json={"username": username, "password": "secret123"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.mark.asyncio
async def test_scrape_source_lifecycle_preserves_discovered_records(client, monkeypatch):
    import importlib

    username = "testuser_scrape_source_admin"
    token = await _admin_token(client, username)
    headers = {"Authorization": f"Bearer {token}"}
    source_url = "https://source-management.test/feed"
    canonical_video_url = "https://source-management.test/video/1"
    source_routes = importlib.import_module("app.routes.admin.sources")

    async def allow_public(_url):
        return True, ""

    async def discover(_url, _adapter):
        return "source", [{
            "url": f"{canonical_video_url}?utm_source=test",
            "title": "Discovered video",
        }]

    monkeypatch.setattr(source_routes, "_validate_public_http_url", allow_public)
    monkeypatch.setattr(source_routes, "discover_source", discover)
    source_id = None
    try:
        created = await client.post(
            "/api/admin/scrape/sources",
            json={
                "name": "Initial source",
                "url": source_url,
                "adapter": "rss",
                "enabled": True,
                "interval_minutes": 30,
            },
            headers=headers,
        )
        assert created.status_code == 201, created.text
        source_id = created.json()["id"]

        duplicate = await client.post(
            "/api/admin/scrape/sources",
            json={
                "name": "Duplicate source",
                "url": source_url,
                "adapter": "rss",
                "interval_minutes": 30,
            },
            headers=headers,
        )
        assert duplicate.status_code == 409

        updated = await client.put(
            f"/api/admin/scrape/sources/{source_id}",
            json={
                "name": "Paused source",
                "url": source_url,
                "adapter": "rss",
                "enabled": False,
                "interval_minutes": 120,
            },
            headers=headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["enabled"] is False
        assert updated.json()["interval_minutes"] == 120

        synced = await client.post(
            f"/api/admin/scrape/sources/{source_id}/sync", headers=headers
        )
        assert synced.status_code == 200, synced.text
        assert synced.json()["created"] == 1

        listed = await client.get("/api/admin/scrape/sources", headers=headers)
        source = next(
            row for row in listed.json()["sources"] if row["id"] == source_id
        )
        assert source["name"] == "Paused source"
        assert source["last_synced_at"] is not None

        deleted = await client.delete(
            f"/api/admin/scrape/sources/{source_id}", headers=headers
        )
        assert deleted.status_code == 200, deleted.text

        async with AsyncSessionLocal() as db:
            video = (
                await db.execute(
                    select(ScrapedVideoInfo).where(
                        ScrapedVideoInfo.canonical_url == canonical_video_url
                    )
                )
            ).scalar_one()
            assert video.source_id is None
            assert await db.get(ScrapeSource, source_id) is None
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(ScrapedVideoInfo).where(
                    ScrapedVideoInfo.canonical_url == canonical_video_url
                )
            )
            if source_id is not None:
                await db.execute(
                    delete(ScrapeSource).where(ScrapeSource.id == source_id)
                )
            await db.execute(
                delete(ScrapeSource).where(ScrapeSource.url == source_url)
            )
            await db.execute(delete(User).where(User.username == username))
            await db.commit()

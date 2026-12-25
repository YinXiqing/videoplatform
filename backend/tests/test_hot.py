"""Redis 播放计数刷回 + 时间窗热榜 测试"""

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal
from app.models import User, Video
from app.counters import record_view, flush_view_counts, hot_video_ids
from config import settings

USER1 = "testuser_hot1"
USER2 = "testuser_hot2"
TITLE_PREFIX = "__hot__"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_hot():
    yield
    async with AsyncSessionLocal() as db:
        vids = [v.id for v in (await db.execute(
            Video.__table__.select().where(Video.title.like(f"{TITLE_PREFIX}%"))
        )).all()]
        if vids:
            await db.execute(delete(Video).where(Video.id.in_(vids)))
        for name in (USER1, USER2):
            await db.execute(delete(User).where(User.username == name))
        await db.commit()
    # 清掉 Redis 中的计数/热榜键
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL)
        async for key in r.scan_iter(match="views:*"):
            await r.delete(key)
        await r.aclose()
    except Exception:
        pass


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


async def _make_video(user_id: int, view_count: int = 0,
                      width: int = 0, height: int = 0) -> int:
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{TITLE_PREFIX} video", filename="__nofile__.mp4",
                  status="approved", user_id=user_id, view_count=view_count,
                  width=width, height=height)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


@pytest.mark.asyncio
async def test_record_and_flush_view_counts(client):
    await _register_login(client, USER1)
    vid = await _make_video(await _user_id(USER1))

    for _ in range(3):
        assert await record_view(vid) is True

    flushed = await flush_view_counts()
    assert flushed >= 1

    async with AsyncSessionLocal() as db:
        v = await db.get(Video, vid)
        assert v.view_count == 3

    # 再刷一次应为 0（GETDEL 已取走）
    assert await flush_view_counts() == 0


@pytest.mark.asyncio
async def test_hot_endpoint_fallback_without_redis_data(client):
    token1 = await _register_login(client, USER1)
    await _register_login(client, USER2)
    # 用超大播放量保证置顶（库里有真实视频数据）
    vid_a = await _make_video(await _user_id(USER1), view_count=999_998)
    vid_b = await _make_video(await _user_id(USER2), view_count=999_999)

    res = await client.get("/api/video/hot?window=24h")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["fallback"] is True
    assert data["videos"][0]["id"] == vid_b
    assert data["videos"][1]["id"] == vid_a


@pytest.mark.asyncio
async def test_hot_ordering_with_redis_data(client):
    token1 = await _register_login(client, USER1)
    await _register_login(client, USER2)
    vid_a = await _make_video(await _user_id(USER1))
    vid_b = await _make_video(await _user_id(USER2))

    for _ in range(5):
        await record_view(vid_a)
    for _ in range(2):
        await record_view(vid_b)

    # 热榜按时间窗内播放次数排序
    ids = await hot_video_ids(24, 10)
    assert ids and ids[0] == vid_a

    res = await client.get("/api/video/hot?window=24h")
    data = res.json()
    assert data["fallback"] is False
    top = [v["id"] for v in data["videos"]]
    assert top[0] == vid_a and vid_b in top

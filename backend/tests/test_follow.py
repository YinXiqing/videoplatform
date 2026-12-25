"""关注/订阅动态流（feed）测试——此前零覆盖，本次补齐"""

import pytest
import pytest_asyncio
from sqlalchemy import delete, or_, select

from app.database import AsyncSessionLocal
from app.models import User, Video, Follow

USER1 = "testuser_flw1"
USER2 = "testuser_flw2"
USER3 = "testuser_flw3"
TITLE_PREFIX = "__flw__"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_follow():
    yield
    async with AsyncSessionLocal() as db:
        vids = [v.id for v in (await db.execute(
            Video.__table__.select().where(Video.title.like(f"{TITLE_PREFIX}%"))
        )).all()]
        if vids:
            await db.execute(delete(Video).where(Video.id.in_(vids)))
        test_ids = select(User.id).where(User.username.in_((USER1, USER2, USER3)))
        # 先删掉所有引用测试用户的关注行（follower 或 followed 任一侧）
        await db.execute(delete(Follow).where(or_(
            Follow.follower_id.in_(test_ids),
            Follow.followed_id.in_(test_ids),
        )))
        for name in (USER1, USER2, USER3):
            await db.execute(delete(User).where(User.username == name))
        await db.commit()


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


async def _make_video(user_id: int, status: str = "approved") -> int:
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{TITLE_PREFIX} video", filename="__nofile__.mp4",
                  status=status, user_id=user_id)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


@pytest.mark.asyncio
async def test_follow_toggle_and_status(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    h1 = {"Authorization": f"Bearer {token1}"}
    uid2 = await _user_id(USER2)

    # 初始未关注
    res = await client.get(f"/api/follow/{uid2}/status", headers=h1)
    assert res.json()["following"] is False

    # 关注
    res = await client.post(f"/api/follow/{uid2}", headers=h1)
    assert res.status_code == 200 and res.json()["following"] is True
    # 状态与计数
    res = await client.get(f"/api/follow/{uid2}/status", headers=h1)
    assert res.json()["following"] is True
    res = await client.get(f"/api/follow/{uid2}/count")
    assert res.json()["followers"] == 1
    # 关注列表
    res = await client.get("/api/follow/list", headers=h1)
    assert any(u["username"] == USER2 for u in res.json()["users"])

    # 取关
    res = await client.post(f"/api/follow/{uid2}", headers=h1)
    assert res.json()["following"] is False
    res = await client.get(f"/api/follow/{uid2}/count")
    assert res.json()["followers"] == 0


@pytest.mark.asyncio
async def test_follow_self_and_missing(client):
    token1 = await _register_login(client, USER1)
    h1 = {"Authorization": f"Bearer {token1}"}
    uid1 = await _user_id(USER1)

    res = await client.post(f"/api/follow/{uid1}", headers=h1)
    assert res.status_code == 400
    res = await client.post("/api/follow/999999", headers=h1)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_feed_content_and_has_new(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    h2 = {"Authorization": f"Bearer {token2}"}

    # 未关注任何作者 → 空 feed
    res = await client.get("/api/follow/feed", headers=h2)
    assert res.status_code == 200
    assert res.json()["videos"] == [] and res.json()["has_new"] is False

    # USER1 发视频，USER2 关注 USER1
    vid = await _make_video(await _user_id(USER1))
    pending_vid = await _make_video(await _user_id(USER1), status="pending")
    uid1 = await _user_id(USER1)
    await client.post(f"/api/follow/{uid1}", headers=h2)

    # feed 只含 approved 视频，且 has_new=True
    res = await client.get("/api/follow/feed", headers=h2)
    data = res.json()
    assert [v["id"] for v in data["videos"]] == [vid]
    assert pending_vid not in [v["id"] for v in data["videos"]]
    assert data["has_new"] is True
    assert data["videos"][0]["author"] == USER1

    # 标记已读 → has_new=False
    res = await client.post("/api/follow/feed/seen", headers=h2)
    assert res.json()["ok"] is True
    res = await client.get("/api/follow/feed", headers=h2)
    assert res.json()["has_new"] is False

    # 新视频发布 → 红点再现
    await _make_video(await _user_id(USER1))
    res = await client.get("/api/follow/feed", headers=h2)
    assert res.json()["has_new"] is True


@pytest.mark.asyncio
async def test_feed_requires_auth(client):
    token1 = await _register_login(client, USER1)
    client.cookies.clear()
    res = await client.get("/api/follow/feed")
    assert res.status_code == 401
    res = await client.post("/api/follow/feed/seen")
    assert res.status_code == 401

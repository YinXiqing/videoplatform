"""播放进度上报/恢复 测试"""

from datetime import datetime

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update

from app.database import AsyncSessionLocal
from app.models import User, Video, WatchHistory

USER1 = "testuser_prog1"
USER2 = "testuser_prog2"
TITLE_PREFIX = "__prog__"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_progress():
    yield
    async with AsyncSessionLocal() as db:
        vids = [v.id for v in (await db.execute(
            Video.__table__.select().where(Video.title.like(f"{TITLE_PREFIX}%"))
        )).all()]
        if vids:
            await db.execute(delete(WatchHistory).where(WatchHistory.video_id.in_(vids)))
            await db.execute(delete(Video).where(Video.id.in_(vids)))
        for name in (USER1, USER2):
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


async def _make_video(user_id: int, status: str = "approved", duration: int = 60) -> int:
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{TITLE_PREFIX} video", filename="__nofile__.mp4",
                  status=status, user_id=user_id, duration=duration)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


@pytest.mark.asyncio
async def test_progress_upsert_and_fetch(client):
    token = await _register_login(client, USER1)
    h = {"Authorization": f"Bearer {token}"}
    vid = await _make_video(await _user_id(USER1), duration=120)

    # 上报 30s
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": 30}, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["progress_seconds"] == 30

    # 取回
    res = await client.get(f"/api/video/progress/{vid}", headers=h)
    assert res.json()["progress_seconds"] == 30

    # 更新为 45s（同一行 upsert，不新增记录）
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": 45}, headers=h)
    assert res.json()["progress_seconds"] == 45
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(WatchHistory).where(WatchHistory.video_id == vid))).scalars().all()
        assert len(rows) == 1

    # 历史接口带进度
    res = await client.get("/api/video/history", headers=h)
    assert res.status_code == 200, res.text
    item = next(x for x in res.json()["history"] if x["video"]["id"] == vid)
    assert item["progress_seconds"] == 45

    # 未观看过的视频进度为 0
    vid2 = await _make_video(await _user_id(USER1), duration=120, )
    res = await client.get(f"/api/video/progress/{vid2}", headers=h)
    assert res.json()["progress_seconds"] == 0


@pytest.mark.asyncio
async def test_progress_resets_when_finished(client):
    token = await _register_login(client, USER1)
    h = {"Authorization": f"Bearer {token}"}
    vid = await _make_video(await _user_id(USER1), duration=60)

    # 剩余不足 10s → 视为看完，归零
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": 55}, headers=h)
    assert res.json()["progress_seconds"] == 0
    # 播完上报 duration → 归零
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": 60}, headers=h)
    assert res.json()["progress_seconds"] == 0
    # 正常进度不受影响
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": 30}, headers=h)
    assert res.json()["progress_seconds"] == 30


@pytest.mark.asyncio
async def test_history_can_filter_unfinished_videos(client):
    token = await _register_login(client, USER1)
    headers = {"Authorization": f"Bearer {token}"}
    user_id = await _user_id(USER1)
    unfinished = await _make_video(user_id, duration=120)
    finished = await _make_video(user_id, duration=120)

    await client.post(
        f"/api/video/progress/{unfinished}",
        json={"progress_seconds": 30},
        headers=headers,
    )
    await client.post(
        f"/api/video/progress/{finished}",
        json={"progress_seconds": 0},
        headers=headers,
    )

    res = await client.get(
        "/api/video/history",
        params={"unfinished": "true"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert [item["video"]["id"] for item in res.json()["history"]] == [unfinished]


@pytest.mark.asyncio
async def test_history_can_sort_by_playback_progress(client):
    token = await _register_login(client, USER1)
    headers = {"Authorization": f"Bearer {token}"}
    user_id = await _user_id(USER1)
    lower_progress = await _make_video(user_id, duration=120)
    higher_progress = await _make_video(user_id, duration=120)
    for video_id, progress in ((lower_progress, 25), (higher_progress, 70)):
        await client.post(
            f"/api/video/progress/{video_id}",
            json={"progress_seconds": progress},
            headers=headers,
        )

    res = await client.get(
        "/api/video/history",
        params={"sort_by": "progress_seconds", "sort_order": "desc"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert [item["video"]["id"] for item in res.json()["history"]] == [
        higher_progress,
        lower_progress,
    ]


@pytest.mark.asyncio
async def test_history_can_filter_by_date_range(client):
    token = await _register_login(client, USER1)
    headers = {"Authorization": f"Bearer {token}"}
    user_id = await _user_id(USER1)
    video_ids = [
        await _make_video(user_id, duration=120)
        for _ in range(3)
    ]
    for video_id in video_ids:
        await client.post(
            f"/api/video/progress/{video_id}",
            json={"progress_seconds": 30},
            headers=headers,
        )

    timestamps = (
        datetime(2026, 12, 31, 23, 59, 59),
        datetime(2027, 1, 1, 12),
        datetime(2027, 1, 2),
    )
    async with AsyncSessionLocal() as db:
        for video_id, watched_at in zip(video_ids, timestamps):
            await db.execute(
                update(WatchHistory)
                .where(
                    WatchHistory.user_id == user_id,
                    WatchHistory.video_id == video_id,
                )
                .values(watched_at=watched_at)
            )
        await db.commit()

    res = await client.get(
        "/api/video/history",
        params={
            "start_at": "2027-01-01T00:00:00+00:00",
            "end_before": "2027-01-02T00:00:00+00:00",
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert [item["video"]["id"] for item in res.json()["history"]] == [video_ids[1]]

    res = await client.get(
        "/api/video/history",
        params={
            "start_at": "2027-01-02T00:00:00+00:00",
            "end_before": "2027-01-01T00:00:00+00:00",
        },
        headers=headers,
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_remove_history_entry_only_affects_current_user(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    headers1 = {"Authorization": f"Bearer {token1}"}
    headers2 = {"Authorization": f"Bearer {token2}"}
    video_id = await _make_video(await _user_id(USER1), duration=120)
    await client.post(
        f"/api/video/progress/{video_id}",
        json={"progress_seconds": 30},
        headers=headers1,
    )

    res = await client.delete(f"/api/video/history/{video_id}", headers=headers2)
    assert res.status_code == 200, res.text
    res = await client.get(f"/api/video/progress/{video_id}", headers=headers1)
    assert res.json()["progress_seconds"] == 30

    res = await client.delete(f"/api/video/history/{video_id}", headers=headers1)
    assert res.status_code == 200, res.text
    res = await client.get(f"/api/video/progress/{video_id}", headers=headers1)
    assert res.json()["progress_seconds"] == 0
    res = await client.get("/api/video/history", headers=headers1)
    assert all(item["video"]["id"] != video_id for item in res.json()["history"])


@pytest.mark.asyncio
async def test_batch_remove_history_is_scoped_to_current_user(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    headers1 = {"Authorization": f"Bearer {token1}"}
    headers2 = {"Authorization": f"Bearer {token2}"}
    user_id = await _user_id(USER1)
    video_ids = [
        await _make_video(user_id, duration=120),
        await _make_video(user_id, duration=120),
    ]
    for video_id in video_ids:
        await client.post(
            f"/api/video/progress/{video_id}",
            json={"progress_seconds": 30},
            headers=headers1,
        )

    res = await client.post(
        "/api/video/history/batch-delete",
        json={"video_ids": video_ids},
        headers=headers2,
    )
    assert res.status_code == 200, res.text
    assert res.json()["deleted_count"] == 0

    res = await client.post(
        "/api/video/history/batch-delete",
        json={"video_ids": video_ids},
        headers=headers1,
    )
    assert res.status_code == 200, res.text
    assert res.json()["deleted_count"] == 2
    res = await client.get("/api/video/history", headers=headers1)
    assert all(item["video"]["id"] not in video_ids for item in res.json()["history"])


@pytest.mark.asyncio
async def test_progress_requires_auth_and_approved(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    vid = await _make_video(await _user_id(USER1))
    h2 = {"Authorization": f"Bearer {token2}"}

    # 未登录 401（清掉登录时种的 cookie）
    client.cookies.clear()
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": 10})
    assert res.status_code == 401

    # 非 approved 视频 404
    pending = await _make_video(await _user_id(USER1), status="pending")
    res = await client.post(f"/api/video/progress/{pending}", json={"progress_seconds": 10}, headers=h2)
    assert res.status_code == 404

    # 负数 clamp 为 0
    res = await client.post(f"/api/video/progress/{vid}", json={"progress_seconds": -5}, headers=h2)
    assert res.status_code == 200, res.text
    assert res.json()["progress_seconds"] == 0

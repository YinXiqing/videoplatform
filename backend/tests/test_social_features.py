"""分类 / 评论 / 举报 集成测试"""

import pytest
import pytest_asyncio
from sqlalchemy import delete

from app.database import AsyncSessionLocal
from app.models import User, Video, Category, Comment, Report, WatchHistory

USER1 = "testuser_cat1"
USER2 = "testuser_cat2"
ADMIN = "testuser_catadmin"
TITLE_PREFIX = "__test__"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_social():
    """测试后清理本文件创建的数据"""
    yield
    async with AsyncSessionLocal() as db:
        vid_ids = [v.id for v in (await db.execute(
            Video.__table__.select().where(Video.title.like(f"{TITLE_PREFIX}%"))
        )).all()]
        await db.execute(delete(Report).where(Report.video_id.in_(vid_ids)))
        await db.execute(delete(Comment).where(Comment.video_id.in_(vid_ids)))
        await db.execute(delete(WatchHistory).where(WatchHistory.video_id.in_(vid_ids)))
        await db.execute(delete(Video).where(Video.id.in_(vid_ids)))
        await db.execute(delete(Category).where(Category.name.like(f"{TITLE_PREFIX}%")))
        for name in (USER1, USER2, ADMIN):
            await db.execute(delete(User).where(User.username == name))
        await db.commit()


async def _register_login(client, username):
    payload = {"username": username, "email": f"{username}@example.com", "password": "secret123"}
    res = await client.post("/api/auth/register", json=payload)
    assert res.status_code == 201, res.text
    res = await client.post("/api/auth/login", json={"username": username, "password": "secret123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


async def _make_video(user_id: int, status: str = "approved", category_id: int | None = None) -> int:
    async with AsyncSessionLocal() as db:
        v = Video(title=f"{TITLE_PREFIX} video", filename="__test__.mp4",
                  status=status, user_id=user_id, category_id=category_id)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        return v.id


async def _make_admin(token: str):
    async with AsyncSessionLocal() as db:
        from app.deps import get_current_user  # noqa
        # 直接在库中提权
        from sqlalchemy import select as sa_select
        u = (await db.execute(sa_select(User).where(User.username == ADMIN))).scalar_one()
        u.role = "admin"
        await db.commit()


# ---------- 分类 ----------

@pytest.mark.asyncio
async def test_categories_seeded(client):
    res = await client.get("/api/video/categories")
    assert res.status_code == 200
    cats = res.json()["categories"]
    assert isinstance(cats, list)
    assert any(c["video_count"] >= 0 for c in cats)


@pytest.mark.asyncio
async def test_admin_category_crud_and_filter(client):
    token = await _register_login(client, ADMIN)
    await _make_admin(token)
    headers = {"Authorization": f"Bearer {token}"}

    # 创建
    res = await client.post("/api/admin/categories", json={"name": f"{TITLE_PREFIX}测试分类"}, headers=headers)
    assert res.status_code == 201, res.text
    slug = res.json()["category"]["slug"]
    assert slug
    # 重名 400
    res = await client.post("/api/admin/categories", json={"name": f"{TITLE_PREFIX}测试分类"}, headers=headers)
    assert res.status_code == 400
    # 用户列表可见
    res = await client.get("/api/video/categories")
    assert any(c["slug"] == slug for c in res.json()["categories"])
    # 列表按分类过滤
    u1 = await _register_login(client, USER1)
    from app.database import AsyncSessionLocal as S
    async with S() as db:
        from sqlalchemy import select as sa_select
        cat_id = (await db.execute(sa_select(Category.id).where(Category.slug == slug))).scalar_one()
        from app.deps import get_current_user  # noqa
    vid = await _make_video(await _user_id(USER1), category_id=cat_id)
    res = await client.get(f"/api/video/list?category={slug}")
    assert res.status_code == 200
    assert any(v["id"] == vid for v in res.json()["videos"])
    assert all(v["category"] == slug for v in res.json()["videos"])
    # 改名
    res = await client.put(f"/api/admin/categories/{cat_id}",
                           json={"description": "desc"}, headers=headers)
    assert res.status_code == 200
    assert res.json()["category"]["description"] == "desc"


async def _user_id(username: str) -> int:
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as db:
        return (await db.execute(sa_select(User.id).where(User.username == username))).scalar_one()


# ---------- 评论 ----------

@pytest.mark.asyncio
async def test_comment_flow(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    vid = await _make_video(await _user_id(USER1))

    # 未登录 401（清掉登录时种的 cookie）
    client.cookies.clear()
    res = await client.post(f"/api/video/comments/{vid}", json={"content": "hi"})
    assert res.status_code == 401
    # 发表
    res = await client.post(f"/api/video/comments/{vid}", json={"content": "第一条评论"},
                            headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 201, res.text
    cid = res.json()["comment"]["id"]
    # 空内容 400
    res = await client.post(f"/api/video/comments/{vid}", json={"content": "  "},
                            headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 400
    # 回复
    res = await client.post(f"/api/video/comments/{vid}",
                            json={"content": "回复", "parent_id": cid},
                            headers={"Authorization": f"Bearer {token2}"})
    assert res.status_code == 201, res.text
    # 列表
    res = await client.get(f"/api/video/comments/{vid}")
    data = res.json()
    assert data["total"] == 2
    assert any(c["parent_id"] == cid for c in data["comments"])
    # 他人删除 403
    res = await client.delete(f"/api/video/comments/{cid}",
                              headers={"Authorization": f"Bearer {token2}"})
    assert res.status_code == 403
    # 作者删除 200
    res = await client.delete(f"/api/video/comments/{cid}",
                              headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 200
    # 已删除的不再计入新删除
    res = await client.delete(f"/api/video/comments/{cid}",
                              headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 404
    # 未审核视频不能评论
    pending_vid = await _make_video(await _user_id(USER1), status="pending")
    res = await client.post(f"/api/video/comments/{pending_vid}", json={"content": "hi"},
                            headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 404


# ---------- 带分类视频的列表接口（回归：MissingGreenlet 500） ----------

@pytest.mark.asyncio
async def test_video_lists_with_category_do_not_500(client):
    token1 = await _register_login(client, USER1)
    uid1 = await _user_id(USER1)
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as db:
        cat = (await db.execute(sa_select(Category).limit(1))).scalars().first()
        assert cat is not None
        v = Video(title=f"{TITLE_PREFIX} cat video", filename="__nofile__.mp4",
                  status="approved", user_id=uid1, category_id=cat.id)
        db.add(v)
        await db.commit()
        await db.refresh(v)
        vid = v.id
    h1 = {"Authorization": f"Bearer {token1}"}

    # 我的视频列表
    res = await client.get("/api/video/my-videos", headers=h1)
    assert res.status_code == 200, res.text
    assert any(x["id"] == vid for x in res.json()["videos"])
    # 管理端列表
    token_a = await _register_login(client, ADMIN)
    await _make_admin(token_a)
    res = await client.get("/api/admin/videos", headers={"Authorization": f"Bearer {token_a}"})
    assert res.status_code == 200, res.text
    # 历史（嵌套 to_dict 路径）
    await client.post(f"/api/video/history/{vid}", headers=h1)
    res = await client.get("/api/video/history", headers=h1)
    assert res.status_code == 200, res.text
    # 作者主页作品列表
    res = await client.get(f"/api/user/{uid1}/videos")
    assert res.status_code == 200, res.text


# ---------- 举报 ----------

@pytest.mark.asyncio
async def test_report_flow(client):
    token1 = await _register_login(client, USER1)
    token2 = await _register_login(client, USER2)
    vid = await _make_video(await _user_id(USER1))

    # 未登录 401（清掉登录时种的 cookie）
    client.cookies.clear()
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "垃圾广告"})
    assert res.status_code == 401
    # 无效类型 400
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "乱写"},
                            headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 400
    # 提交
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "垃圾广告", "detail": "ddd"},
                            headers={"Authorization": f"Bearer {token1}"})
    assert res.status_code == 201, res.text
    rid = res.json()["report_id"]
    # 重复提交 → 同一单
    res = await client.post(f"/api/video/report/{vid}", json={"reason": "其他"},
                            headers={"Authorization": f"Bearer {token1}"})
    assert res.json()["report_id"] == rid

    # 管理员查看与处理
    token_a = await _register_login(client, ADMIN)
    await _make_admin(token_a)
    headers = {"Authorization": f"Bearer {token_a}"}
    res = await client.get("/api/admin/reports", headers=headers)
    assert res.status_code == 200
    assert any(r["id"] == rid for r in res.json()["reports"])
    # 普通用户 403
    res = await client.get("/api/admin/reports",
                           headers={"Authorization": f"Bearer {token2}"})
    assert res.status_code == 403
    # 下架处理
    res = await client.patch(f"/api/admin/reports/{rid}", json={"action": "take_down"}, headers=headers)
    assert res.status_code == 200, res.text
    async with AsyncSessionLocal() as db:
        v = await db.get(Video, vid)
        assert v.status == "rejected"
    # 重复处理 400
    res = await client.patch(f"/api/admin/reports/{rid}", json={"action": "dismiss"}, headers=headers)
    assert res.status_code == 400

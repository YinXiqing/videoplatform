import pytest
from sqlalchemy import delete

from app import worker
from app.database import AsyncSessionLocal
from app.models import User, Video
from app.tasks import transcode_hls


@pytest.mark.asyncio
async def test_arq_cron_wrappers_accept_context_and_call_jobs(monkeypatch):
    calls = []

    async def flush():
        calls.append("flush")
        return 1

    async def recover():
        calls.append("recover")
        return 2

    async def sync():
        calls.append("sync")
        return 3

    monkeypatch.setattr(worker, "_flush_view_counts", flush)
    monkeypatch.setattr(worker, "_recover_stale_background_jobs", recover)
    monkeypatch.setattr(worker, "_sync_due_scrape_sources", sync)

    assert await worker.flush_view_counts({}) == 1
    assert await worker.recover_stale_background_jobs({}) == 2
    assert await worker.sync_due_scrape_sources({}) == 3
    assert calls == ["flush", "recover", "sync"]


@pytest.mark.asyncio
async def test_transcode_marks_missing_source_without_invoking_ffmpeg(monkeypatch, tmp_path):
    username = "testuser_missing_transcode"
    async with AsyncSessionLocal() as db:
        user = User(
            username=username,
            email=f"{username}@example.com",
            password_hash="unused",
        )
        db.add(user)
        await db.flush()
        video = Video(
            title="missing source",
            filename="missing.mp4",
            user_id=user.id,
            transcode_status="queued",
        )
        db.add(video)
        await db.commit()
        video_id = video.id

    try:
        def unexpected_reservation(_size):
            pytest.fail("missing source should be handled before reserving storage")

        monkeypatch.setattr("app.tasks.reserve_storage", unexpected_reservation)
        await transcode_hls(video_id, str(tmp_path / "missing.mp4"))

        async with AsyncSessionLocal() as db:
            video = await db.get(Video, video_id)
            assert video.transcode_status == "failed"
            assert video.transcode_error == "源视频文件不存在，无法转码。"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Video).where(Video.id == video_id))
            await db.execute(delete(User).where(User.username == username))
            await db.commit()

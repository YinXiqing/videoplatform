from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from app.database import AsyncSessionLocal
from app.models import ScrapeAttempt, ScrapedVideoInfo, User, Video
from app.storage import reserve_storage
from app.tasks import recover_stale_background_jobs
from config import settings


@pytest.mark.asyncio
async def test_recovery_fails_stale_jobs_but_preserves_live_heartbeats(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "UPLOAD_FOLDER", tmp_path)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    stale_at = now - timedelta(
        seconds=settings.SCRAPE_JOB_TIMEOUT_SECONDS
        + settings.SCRAPE_JOB_RECOVERY_GRACE_SECONDS
        + 60
    )
    username = "testuser_scrape_recovery"

    async with AsyncSessionLocal() as db:
        user = User(
            username=username,
            email=f"{username}@example.com",
            password_hash="unused",
        )
        db.add(user)
        await db.flush()

        stale_queued = ScrapedVideoInfo(
            source_url="https://recovery.test/stale-queued",
            download_status="downloading",
            pipeline_state="queued",
            download_queued_at=stale_at,
        )
        stale_running = ScrapedVideoInfo(
            source_url="https://recovery.test/stale-running",
            download_status="downloading",
            pipeline_state="downloading",
        )
        live_download = ScrapedVideoInfo(
            source_url="https://recovery.test/live-download",
            download_status="downloading",
            pipeline_state="downloading",
            download_queued_at=stale_at,
        )
        db.add_all([stale_queued, stale_running, live_download])
        await db.flush()
        scrape_reservation = reserve_storage(100)
        stale_attempt = ScrapeAttempt(
            scraped_id=stale_running.id,
            phase="download",
            status="running",
            started_at=stale_at,
            heartbeat_at=stale_at,
            storage_reservation_token=scrape_reservation,
        )
        live_attempt = ScrapeAttempt(
            scraped_id=live_download.id,
            phase="download",
            status="running",
            started_at=stale_at,
            heartbeat_at=now,
        )
        transcode_reservation = reserve_storage(100)
        stale_transcode = Video(
            title="stale transcode",
            filename="recovery-stale.mp4",
            user_id=user.id,
            transcode_status="processing",
            updated_at=stale_at,
            storage_reservation_token=transcode_reservation,
        )
        live_transcode = Video(
            title="live transcode",
            filename="recovery-live.mp4",
            user_id=user.id,
            transcode_status="processing",
            updated_at=now,
        )
        db.add_all([stale_attempt, live_attempt, stale_transcode, live_transcode])
        await db.commit()
        ids = {
            "stale_queued": stale_queued.id,
            "stale_running": stale_running.id,
            "live_download": live_download.id,
            "stale_attempt": stale_attempt.id,
            "live_attempt": live_attempt.id,
            "stale_transcode": stale_transcode.id,
            "live_transcode": live_transcode.id,
        }

    try:
        recovered = await recover_stale_background_jobs()
        assert recovered == 3

        async with AsyncSessionLocal() as db:
            stale_queued = await db.get(ScrapedVideoInfo, ids["stale_queued"])
            stale_running = await db.get(ScrapedVideoInfo, ids["stale_running"])
            live_download = await db.get(ScrapedVideoInfo, ids["live_download"])
            stale_attempt = await db.get(ScrapeAttempt, ids["stale_attempt"])
            live_attempt = await db.get(ScrapeAttempt, ids["live_attempt"])
            stale_transcode = await db.get(Video, ids["stale_transcode"])
            live_transcode = await db.get(Video, ids["live_transcode"])

            assert stale_queued.download_status == "failed"
            assert stale_running.download_status == "failed"
            assert stale_attempt.status == "failed"
            assert live_download.download_status == "downloading"
            assert live_attempt.status == "running"
            assert stale_attempt.storage_reservation_token is None
            assert not (tmp_path / ".storage-reservations" /
                        f"{scrape_reservation}.json").exists()
            assert stale_transcode.transcode_status == "failed"
            assert stale_transcode.storage_reservation_token is None
            assert not (tmp_path / ".storage-reservations" /
                        f"{transcode_reservation}.json").exists()
            assert live_transcode.transcode_status == "processing"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(ScrapedVideoInfo).where(
                    ScrapedVideoInfo.id.in_(
                        [ids["stale_queued"], ids["stale_running"], ids["live_download"]]
                    )
                )
            )
            await db.execute(
                delete(Video).where(
                    Video.id.in_([ids["stale_transcode"], ids["live_transcode"]])
                )
            )
            await db.execute(delete(User).where(User.username == username))
            await db.commit()

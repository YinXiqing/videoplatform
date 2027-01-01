from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.routes.video import browse


class FakeVideo:
    id = 12
    user_id = 7
    status = "pending"
    hls_ready = False
    filename = "source.mp4"
    transcode_status = "failed"
    transcode_progress = 73
    transcode_error = "previous failure"

    def to_dict(self):
        return {
            "id": self.id,
            "transcode_status": self.transcode_status,
            "transcode_progress": self.transcode_progress,
            "transcode_error": self.transcode_error,
        }


class FakeDb:
    def __init__(self, video):
        self.video = video

    async def get(self, model, video_id):
        return self.video if video_id == self.video.id else None

    async def execute(self, statement):
        return SimpleNamespace(rowcount=1)

    async def commit(self):
        pass


@pytest.mark.asyncio
async def test_retry_transcode_requeues_failed_video(tmp_path, monkeypatch):
    video = FakeVideo()
    db = FakeDb(video)
    source_file = tmp_path / video.filename
    source_file.write_bytes(b"video")
    jobs = []

    async def fake_enqueue(name, *args):
        jobs.append((name, args))

    monkeypatch.setattr(
        browse, "settings", SimpleNamespace(UPLOAD_FOLDER=tmp_path)
    )
    monkeypatch.setattr("app.task_queue.enqueue", fake_enqueue)

    result = await browse.retry_video_transcode(
        video.id, db, SimpleNamespace(id=video.user_id)
    )

    assert video.transcode_status == "queued"
    assert video.transcode_progress == 0
    assert video.transcode_error is None
    assert result["video"]["transcode_status"] == "queued"
    assert jobs == [("transcode_hls", (video.id, str(source_file)))]


@pytest.mark.asyncio
async def test_retry_transcode_rejects_another_users_video(tmp_path, monkeypatch):
    video = FakeVideo()
    monkeypatch.setattr(
        browse, "settings", SimpleNamespace(UPLOAD_FOLDER=tmp_path)
    )

    with pytest.raises(HTTPException) as exc:
        await browse.retry_video_transcode(
            video.id, FakeDb(video), SimpleNamespace(id=video.user_id + 1)
        )

    assert exc.value.status_code == 404

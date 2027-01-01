from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.routes.video import upload
from app.storage import StorageQuotaExceeded
from config import settings


@pytest.mark.asyncio
async def test_upload_reservation_uses_known_upload_size(monkeypatch):
    requested = []

    def reserve(size):
        requested.append(size)
        return "reservation"

    monkeypatch.setattr(upload, "reserve_storage", reserve)
    monkeypatch.setattr(upload, "release_storage_reservation", lambda _token: None)

    async def endpoint(**_kwargs):
        return {"ok": True}

    guarded_endpoint = upload._reserve_upload_storage(endpoint)
    result = await guarded_endpoint(video=SimpleNamespace(size=123), cover=None)

    assert result == {"ok": True}
    assert requested == [123 + settings.MAX_COVER_SIZE]


@pytest.mark.asyncio
async def test_upload_rejects_when_shared_storage_quota_is_full(monkeypatch):
    def reserve(_size):
        raise StorageQuotaExceeded("storage full")

    monkeypatch.setattr(upload, "reserve_storage", reserve)

    async def endpoint(**_kwargs):
        pytest.fail("upload should not start after quota rejection")

    guarded_endpoint = upload._reserve_upload_storage(endpoint)
    with pytest.raises(HTTPException) as error:
        await guarded_endpoint(video=SimpleNamespace(size=123))

    assert error.value.status_code == 507
    assert error.value.detail == "storage full"

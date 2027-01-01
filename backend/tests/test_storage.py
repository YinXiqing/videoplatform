from concurrent.futures import ThreadPoolExecutor
import json

import pytest

import app.storage as storage
from app.storage import (
    StorageQuotaExceeded,
    release_storage_reservation,
    reserve_storage,
)
from config import settings


def test_storage_reservations_count_existing_files_and_release(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_FOLDER", tmp_path)
    monkeypatch.setattr(settings, "MAX_UPLOAD_STORAGE_SIZE", 10)
    (tmp_path / "existing.mp4").write_bytes(b"12345")

    token = reserve_storage(5)
    with pytest.raises(StorageQuotaExceeded):
        reserve_storage(1)

    release_storage_reservation(token)
    another_token = reserve_storage(5)
    release_storage_reservation(another_token)


def test_concurrent_reservations_cannot_overbook_quota(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_FOLDER", tmp_path)
    monkeypatch.setattr(settings, "MAX_UPLOAD_STORAGE_SIZE", 10)

    def reserve():
        try:
            return reserve_storage(6)
        except StorageQuotaExceeded:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        tokens = list(executor.map(lambda _: reserve(), range(2)))

    successful = [token for token in tokens if token]
    assert len(successful) == 1
    release_storage_reservation(successful[0])


def test_expired_reservations_do_not_block_new_writes(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_FOLDER", tmp_path)
    monkeypatch.setattr(settings, "MAX_UPLOAD_STORAGE_SIZE", 10)

    token = reserve_storage(10)
    reservation = tmp_path / ".storage-reservations" / f"{token}.json"
    reservation.write_text(json.dumps({"bytes": 10, "expires_at": 0}))

    new_token = reserve_storage(10)
    assert not reservation.exists()
    release_storage_reservation(new_token)


def test_invalid_reservation_records_fail_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_FOLDER", tmp_path)
    monkeypatch.setattr(settings, "MAX_UPLOAD_STORAGE_SIZE", 10)
    reservations = tmp_path / ".storage-reservations"
    reservations.mkdir()
    (reservations / "invalid.json").write_text("{}")

    with pytest.raises(RuntimeError, match="Invalid storage reservation record"):
        storage.reserve_storage(1)

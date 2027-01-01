"""Quota reservations for writes into the shared upload directory."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import time
import uuid

from config import settings

_RESERVATION_TTL_SECONDS = 24 * 60 * 60


class StorageQuotaExceeded(RuntimeError):
    pass


def _paths() -> tuple[Path, Path, Path]:
    root = settings.UPLOAD_FOLDER
    reservations = root / ".storage-reservations"
    reservations.mkdir(parents=True, exist_ok=True)
    lock_path = reservations / "lock"
    return root, reservations, lock_path


@contextmanager
def _storage_lock(lock_path: Path):
    with lock_path.open("a+b") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _directory_usage(root: Path, reservations: Path) -> int:
    total = 0
    for current, directories, filenames in os.walk(root, followlinks=False):
        if Path(current) == reservations:
            directories.clear()
            continue
        for filename in filenames:
            total += (Path(current) / filename).lstat().st_size
    return total


def _active_reservations(reservations: Path, now: float) -> int:
    total = 0
    for path in reservations.glob("*.json"):
        try:
            record = json.loads(path.read_text())
            expires_at = float(record["expires_at"])
            reserved_bytes = int(record["bytes"])
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as e:
            raise RuntimeError(f"Invalid storage reservation record: {path.name}") from e
        if expires_at <= now:
            path.unlink(missing_ok=True)
            continue
        if reserved_bytes < 0:
            raise RuntimeError(f"Invalid storage reservation size: {path.name}")
        total += reserved_bytes
    return total


def reserve_storage(bytes_required: int) -> str:
    if bytes_required <= 0:
        raise ValueError("Storage reservation must be positive")
    quota = settings.MAX_UPLOAD_STORAGE_SIZE
    if quota <= 0:
        raise RuntimeError("MAX_UPLOAD_STORAGE_SIZE must be positive")

    root, reservations, lock_path = _paths()
    token = uuid.uuid4().hex
    now = time.time()
    with _storage_lock(lock_path):
        used = _directory_usage(root, reservations)
        reserved = _active_reservations(reservations, now)
        if used + reserved + bytes_required > quota:
            raise StorageQuotaExceeded(
                "存储空间不足，清理旧视频或调整 MAX_UPLOAD_STORAGE_SIZE 后重试"
            )
        record = {
            "bytes": bytes_required,
            "expires_at": now + _RESERVATION_TTL_SECONDS,
        }
        temporary = reservations / f".{token}.tmp"
        temporary.write_text(json.dumps(record))
        os.replace(temporary, reservations / f"{token}.json")
    return token


def release_storage_reservation(token: str) -> None:
    if not token or not token.isascii() or not token.isalnum():
        raise ValueError("Invalid storage reservation token")
    _, reservations, lock_path = _paths()
    with _storage_lock(lock_path):
        (reservations / f"{token}.json").unlink(missing_ok=True)

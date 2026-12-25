"""播放计数与时间窗热榜（Redis）；Redis 不可用时回退直写 PG。

- 每次有效播放：`views:total:{video_id}` INCR（定期刷回 PG）+ 小时桶 ZSET ZINCRBY（热榜数据源）
- 小时桶保留 30 天，热榜按窗口合并 N 个小时桶取 Top
- flush_view_counts 由 worker cron 每 5 分钟执行，GETDEL 原子取走累计值
"""

import asyncio
import datetime
import uuid

from app.logger import logger
from config import settings

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None

TOTAL_PREFIX = "views:total:"
HOUR_PREFIX = "views:h:"
HOUR_KEY_TTL = 30 * 24 * 3600  # 小时桶保留 30 天

_client = None
_lock = asyncio.Lock()


async def _get_client():
    global _client
    if _client is not None:
        return _client
    async with _lock:
        if _client is None:
            _client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        return _client


def _hour_key(dt: datetime.datetime) -> str:
    return HOUR_PREFIX + dt.strftime("%Y%m%d%H")


async def record_view(video_id: int) -> bool:
    """有效播放计数一次。返回 True 表示已记入 Redis；False 表示 Redis 不可用，调用方直写 PG。"""
    if aioredis is None:
        return False
    try:
        r = await _get_client()
        now = datetime.datetime.now(datetime.timezone.utc)
        key = _hour_key(now)
        async with r.pipeline(transaction=True) as p:
            p.incr(TOTAL_PREFIX + str(video_id))
            p.zincrby(key, 1, str(video_id))
            p.expire(key, HOUR_KEY_TTL)
            await p.execute()
        return True
    except Exception as e:
        logger.warning("redis_record_view_failed", video_id=video_id, error=str(e))
        return False


async def flush_view_counts() -> int:
    """把 views:total:* 累计计数刷回 PG（GETDEL 原子取走），返回刷新的视频数。"""
    from app.database import AsyncSessionLocal
    from app.models import Video
    from sqlalchemy import update

    try:
        r = await _get_client()
        flushed = 0
        async for key in r.scan_iter(match=TOTAL_PREFIX + "*"):
            try:
                vid = int(key.rsplit(":", 1)[-1])
            except ValueError:
                continue
            val = await r.getdel(key)
            if not val or int(val) <= 0:
                continue
            try:
                async with AsyncSessionLocal() as db:
                    await db.execute(
                        update(Video).where(Video.id == vid)
                        .values(view_count=Video.view_count + int(val)))
                    await db.commit()
                flushed += 1
            except Exception as e:
                logger.warning("flush_view_count_row_failed", video_id=vid, error=str(e))
        return flushed
    except Exception as e:
        logger.warning("flush_view_counts_failed", error=str(e))
        return 0


async def hot_video_ids(window_hours: int, limit: int) -> list[int]:
    """时间窗热榜 Top 视频 ID（合并 N 个小时桶，按播放次数降序）。无数据/不可用返回空列表。"""
    if aioredis is None:
        return []
    try:
        r = await _get_client()
        now = datetime.datetime.now(datetime.timezone.utc)
        keys = [_hour_key(now - datetime.timedelta(hours=i)) for i in range(window_hours)]
        tmp = f"views:tmp:{uuid.uuid4().hex}"
        await r.zunionstore(tmp, keys)
        try:
            rows = await r.zrevrange(tmp, 0, limit - 1, withscores=True)
            return [int(vid) for vid, _ in rows]
        finally:
            await r.delete(tmp)
    except Exception as e:
        logger.warning("hot_video_ids_failed", error=str(e))
        return []

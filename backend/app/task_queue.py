"""任务入队封装：ARQ 优先；Redis 不可用时回退进程内执行（仅本地开发兜底）。

生产环境必须保证 Redis 可用——回退到进程内执行的任务会随 API 进程重启丢失。
"""

import asyncio

from arq import create_pool
from arq.connections import RedisSettings
from app.logger import logger
from config import settings

_pool = None
_pool_lock = asyncio.Lock()


async def _get_pool():
    global _pool
    if _pool is not None:
        return _pool
    async with _pool_lock:
        if _pool is None:
            _pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    return _pool


async def close_pool():
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None


async def enqueue(name: str, *args, _job_id: str | None = None, **kwargs) -> bool:
    """把任务入队到 ARQ。返回是否成功入队（失败时已回退进程内执行）。"""
    try:
        pool = await _get_pool()
        await pool.enqueue_job(name, *args, _job_id=_job_id, **kwargs)
        return True
    except Exception as e:
        logger.error("arq_enqueue_failed", name=name, error=str(e))
        if settings.ENVIRONMENT.lower() in {"production", "prod"}:
            raise RuntimeError("任务队列不可用，生产环境禁止进程内降级") from e
        await _run_inline(name, *args, **kwargs)
        return False


_INLINE_TASKS: dict[str, callable] = {}


def register_inline(name: str, fn):
    """注册进程内回退执行函数（与 ARQ 任务同名）"""
    _INLINE_TASKS[name] = fn


async def _run_inline(name: str, *args, **kwargs):
    fn = _INLINE_TASKS.get(name)
    if fn is None:
        logger.error("inline_fallback_missing", name=name)
        return
    logger.warning("task_running_inline", name=name)

    async def _guarded():
        try:
            await fn(*args, **kwargs)
        except Exception as e:
            logger.error("inline_task_failed", name=name, error=str(e))

    task = asyncio.create_task(_guarded())
    # 保持引用，避免被 GC 回收后任务被取消
    _keepalive.add(task)
    task.add_done_callback(_keepalive.discard)


_keepalive: set[asyncio.Task] = set()


# 注册进程内回退（与 worker.py 的 functions 保持一致）
from app.tasks import transcode_hls, download_scraped_video  # noqa: E402

register_inline("transcode_hls", transcode_hls)
register_inline("download_scraped_video", download_scraped_video)

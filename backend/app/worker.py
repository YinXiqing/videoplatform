"""ARQ Worker 配置：转码、下载等后台任务在独立进程执行。

启动方式：arq app.worker.WorkerSettings
"""

from arq import cron
from arq.connections import RedisSettings
from app.logger import setup_logging
from app.tasks import transcode_hls, download_scraped_video
from app.counters import flush_view_counts
from config import settings

setup_logging()


async def startup(ctx):
    # worker 重启后队列中未完成的任务丢失：把卡在 downloading 的抓取记录重置为 failed，
    # 避免前端永远显示"下载中"（用户可在管理后台手动重试）
    from sqlalchemy import update
    from app.database import AsyncSessionLocal
    from app.models import ScrapedVideoInfo
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(ScrapedVideoInfo)
                .where(ScrapedVideoInfo.download_status == "downloading")
                .values(download_status="failed", download_progress=0))
            await db.commit()
    except Exception as e:  # 数据库暂不可用时 worker 照常启动，不阻塞
        from app.logger import logger
        logger.warning("worker_startup_reset_failed", error=str(e))


async def shutdown(ctx):
    pass


# ARQ 总是把 ctx 作为第一个参数传给任务函数（arq/worker.py run_job），
# 而 tasks.py 的函数签名不含 ctx（进程内回退调用 fn(*args) 也不传 ctx），
# 所以在这里用包装函数对接两边。
async def transcode_hls_job(ctx, video_id: int, src_path: str):
    await transcode_hls(video_id, src_path)


async def download_scraped_video_job(ctx, scraped_id: int, source_url: str):
    await download_scraped_video(scraped_id, source_url)


class WorkerSettings:
    functions = [transcode_hls_job, download_scraped_video_job]
    # 播放计数从 Redis 刷回 PG（每 5 分钟），热榜小时桶留在 Redis
    cron_jobs = [cron(flush_view_counts, minute=set(range(0, 60, 5)))]
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    # 转码/下载是重任务（ffmpeg/yt-dlp），控制并发避免打满 CPU
    max_jobs = 2
    job_timeout = 7200  # 下载大文件可能需要较长时间
    keep_result = 3600
    on_startup = startup
    on_shutdown = shutdown

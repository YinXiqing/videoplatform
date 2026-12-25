"""一次性回填脚本：为宽高缺失（width=0）的视频按实际媒体文件探测尺寸。

优先探测原片 mp4，缺失时回退到 HLS index.m3u8（ffprobe 可直接读）。
同步补齐缺失的时长。运行：uv run python backfill_dimensions.py
"""

import asyncio

from app.database import AsyncSessionLocal
from app.models import Video
from app.routes.video.helpers import _probe_media
from config import settings
from sqlalchemy import select


async def main():
    async with AsyncSessionLocal() as db:
        vids = (await db.execute(
            select(Video).where((Video.width == 0) | (Video.height == 0))
        )).scalars().all()

        updated, failed = 0, []
        for v in vids:
            candidates = []
            if v.filename:
                candidates.append(settings.UPLOAD_FOLDER / v.filename)
            candidates.append(settings.UPLOAD_FOLDER / "hls" / str(v.id) / "index.m3u8")

            w = h = dur = 0
            for p in candidates:
                if not p.exists():
                    continue
                w, h, dur = await _probe_media(p)
                if w and h:
                    break

            if w and h:
                v.width, v.height = w, h
                if not v.duration:
                    v.duration = dur
                updated += 1
                print(f"video {v.id}: {w}x{h} dur={dur}s -> {v.title[:30]}")
            else:
                failed.append(v.id)
                print(f"video {v.id}: 探测失败（无可用媒体文件）")

        await db.commit()
        print(f"\n回填完成：成功 {updated} 个，失败 {failed or '无'}")


if __name__ == "__main__":
    asyncio.run(main())

"""感知哈希指纹：帧提取 + dHash + 重复/封禁判定

用于上传时的内容去重与审核闭环：
- 上传时提取若干关键帧，计算 64 位 dHash 入库
- 新上传与库中全部指纹比对（多帧投票），拦截重复内容
- 视频被下架/拒绝时指纹标记 banned，之后相同内容的再上传被直接拦截
"""

import asyncio
import subprocess
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.logger import logger
from app.routes.video.helpers import get_ffmpeg_exe

FRAME_POSITIONS = (5, 25, 50, 75, 95)  # 采样点：时长百分比
FRAME_SIZE = 64                        # 提取帧缩放为 64×64 灰度
DHASH_THRESHOLD = 10                   # 64 位 dHash 汉明距离阈值
MATCH_FRAMES_FOR_DUP = 2               # 至少 2 帧命中同一视频才判为重复


def _extract_frame(src_path: str, t: float) -> bytes | None:
    """提取第 t 秒的 64×64 灰度帧（rawvideo），失败返回 None"""
    cmd = [
        get_ffmpeg_exe(), "-y", "-v", "error",
        "-ss", str(t), "-i", str(src_path),
        "-frames:v", "1",
        "-vf", f"scale={FRAME_SIZE}:{FRAME_SIZE}",
        "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=15)
    except Exception as e:
        logger.warning("fingerprint_frame_error", src=src_path, t=t, error=str(e))
        return None
    if r.returncode != 0 or len(r.stdout) != FRAME_SIZE * FRAME_SIZE:
        return None
    return r.stdout


async def extract_frames(video_path: str, duration: int) -> list[tuple[int, bytes | None]]:
    """并行提取采样帧，返回 [(position_百分比, frame), ...]；太短/失败的视频返回空列表"""
    if not duration or duration < 1:
        return []
    pairs: list[tuple[int, float]] = []
    seen: set[int] = set()
    for p in FRAME_POSITIONS:
        t = max(1, duration * p // 100)
        if t in seen:
            continue
        seen.add(t)
        pairs.append((p, float(t)))
    loop = asyncio.get_running_loop()
    frames = await asyncio.gather(
        *[loop.run_in_executor(None, _extract_frame, video_path, t) for _, t in pairs]
    )
    return [(p, f) for (p, _), f in zip(pairs, frames)]


def dhash64(frame: bytes) -> tuple[int, bool]:
    """计算 64 位 dHash（9×8 网格水平差分）。

    返回 (hash, uniform)；uniform=True 表示帧内容近乎均匀（黑帧/纯色帧），
    这类帧对任何视频都一样，不参与比对。
    """
    if len(frame) != FRAME_SIZE * FRAME_SIZE:
        raise ValueError("frame 必须为 64×64 灰度原始数据")
    sums = [[0.0] * 9 for _ in range(8)]
    counts = [[0] * 9 for _ in range(8)]
    for y in range(FRAME_SIZE):
        row = y * 8 // FRAME_SIZE  # 0..7
        base = y * FRAME_SIZE
        for x in range(FRAME_SIZE):
            col = x * 9 // FRAME_SIZE  # 0..8
            sums[row][col] += frame[base + x]
            counts[row][col] += 1
    grid = [[sums[r][c] / counts[r][c] for c in range(9)] for r in range(8)]

    lo = min(min(row) for row in grid)
    hi = max(max(row) for row in grid)
    if hi - lo < 8.0:
        return 0, True  # 近均匀帧

    h = 0
    for r in range(8):
        for c in range(8):
            if grid[r][c] > grid[r][c + 1]:
                h |= 1 << (r * 8 + c)
    return h, False


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


async def _load_index(db: AsyncSession) -> dict[int, dict]:
    """加载全库指纹索引：{video_id: {"banned": bool, "hashes": set[int]}}"""
    from app.models import VideoFingerprint
    rows = (await db.execute(
        select(VideoFingerprint.video_id, VideoFingerprint.banned, VideoFingerprint.phash)
    )).all()
    index: dict[int, dict] = {}
    for vid, banned, phash in rows:
        entry = index.setdefault(vid, {"banned": False, "hashes": set()})
        entry["banned"] = entry["banned"] or banned
        try:
            entry["hashes"].add(int(phash, 16))
        except ValueError:
            continue
    return index


def check_duplicate(frame_hashes: list[int], index: dict[int, dict]) -> str | None:
    """多帧投票判定。返回 "banned"（命中已下架内容）/ "duplicate" / None"""
    votes: dict[int, int] = {}
    for h in frame_hashes:
        for vid, entry in index.items():
            if any(hamming(h, s) <= DHASH_THRESHOLD for s in entry["hashes"]):
                if entry["banned"]:
                    return "banned"
                votes[vid] = votes.get(vid, 0) + 1
    for n in votes.values():
        if n >= MATCH_FRAMES_FOR_DUP:
            return "duplicate"
    return None


async def analyze_upload(db: AsyncSession, video_path: str, duration: int) -> tuple[str | None, list[tuple[int, int]]]:
    """上传时提取指纹并查重。

    返回 (verdict, fingerprints)：
    - verdict ∈ {None, "duplicate", "banned"}
    - fingerprints 为 [(position, hash), ...]，供通过后入库
    提取失败时 fail-open（verdict=None，指纹为空），不阻断正常上传。
    """
    frames = await extract_frames(video_path, duration)
    fingerprints: list[tuple[int, int]] = []
    hashes: list[int] = []
    for pos, frame in frames:
        if not frame:
            continue
        h, uniform = dhash64(frame)
        if uniform:
            continue
        fingerprints.append((pos, h))
        hashes.append(h)
    if not hashes:
        logger.info("fingerprint_none", src=video_path)
        return None, []
    index = await _load_index(db)
    verdict = check_duplicate(hashes, index)
    logger.info("fingerprint_verdict", src=video_path, verdict=verdict, frames=len(hashes))
    return verdict, fingerprints


async def ban_fingerprints(db: AsyncSession, video_ids: int | list[int]):
    """把指定视频的指纹标记为 banned（下架/拒绝后，相同内容禁止再上传）"""
    from app.models import VideoFingerprint
    if isinstance(video_ids, int):
        video_ids = [video_ids]
    if not video_ids:
        return
    await db.execute(
        update(VideoFingerprint)
        .where(VideoFingerprint.video_id.in_(video_ids))
        .values(banned=True)
    )

"""评论：列表、发表、删除（作者本人或管理员）"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.deps import get_db, get_current_user
from app.models import Video, User, Comment
from app.limiter import limiter

router = APIRouter(tags=["video"])

MAX_COMMENT_LEN = 1000


@router.get("/comments/{video_id}")
async def list_comments(video_id: int, page: int = 1, per_page: int = Query(50, le=100),
                        db: AsyncSession = Depends(get_db)):
    video = await db.get(Video, video_id)
    if not video or video.status != "approved":
        raise HTTPException(404, "视频不存在")
    q = (select(Comment).options(selectinload(Comment.author_rel))
         .where(Comment.video_id == video_id)
         .order_by(Comment.created_at.asc(), Comment.id.asc()))
    total = (await db.execute(
        select(func.count()).where(Comment.video_id == video_id)
    )).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "comments": [c.to_dict() for c in items],
        "total": total,
        "pages": -(-total // per_page),
        "current_page": page,
    }


class CommentCreate(BaseModel):
    content: str
    parent_id: int | None = None


@router.post("/comments/{video_id}", status_code=201)
@limiter.limit("10/minute")  # 防刷屏
async def create_comment(request: Request, video_id: int, data: CommentCreate,
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    video = await db.get(Video, video_id)
    if not video or video.status != "approved":
        raise HTTPException(404, "视频不存在")
    content = data.content.strip()
    if not content or len(content) > MAX_COMMENT_LEN:
        raise HTTPException(400, f"评论内容需为 1-{MAX_COMMENT_LEN} 字符")

    parent_id = None
    if data.parent_id:
        parent = await db.get(Comment, data.parent_id)
        if not parent or parent.video_id != video_id or parent.is_deleted:
            raise HTTPException(400, "回复的评论不存在")
        parent_id = parent.id

    comment = Comment(video_id=video_id, user_id=user.id, parent_id=parent_id, content=content)
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    # to_dict 需要 author_rel
    comment = (await db.execute(
        select(Comment).options(selectinload(Comment.author_rel)).where(Comment.id == comment.id)
    )).scalar_one()
    return {"message": "评论成功", "comment": comment.to_dict()}


@router.delete("/comments/{comment_id}")
async def delete_comment(comment_id: int, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    comment = await db.get(Comment, comment_id)
    if not comment or comment.is_deleted:
        raise HTTPException(404, "评论不存在")
    if comment.user_id != user.id and user.role != "admin":
        raise HTTPException(403, "无权删除该评论")
    # 软删除：保留楼中楼结构，内容清空
    comment.is_deleted = True
    comment.content = ""
    await db.commit()
    return {"message": "评论已删除"}

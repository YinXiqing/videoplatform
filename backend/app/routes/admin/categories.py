"""管理员：分类增删改"""

import re
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.deps import get_db, require_admin
from app.models import Category, Video, User

router = APIRouter(tags=["admin"])


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug if slug else f"cat-{uuid.uuid4().hex[:8]}"


class CategoryCreate(BaseModel):
    name: str
    slug: str = ""
    description: str = ""


class CategoryUpdate(BaseModel):
    name: str | None = None
    slug: str | None = None
    description: str | None = None


async def _check_dup(db: AsyncSession, name: str | None = None, slug: str | None = None,
                     exclude_id: int | None = None):
    q = select(Category)
    if name:
        q = q.where(Category.name == name)
    if slug:
        q = q.where(Category.slug == slug)
    if exclude_id:
        q = q.where(Category.id != exclude_id)
    if name or slug:
        if (await db.execute(q)).scalars().first():
            raise HTTPException(400, "分类名称或 slug 已存在")


@router.post("/categories", status_code=201)
async def create_category(data: CategoryCreate, db: AsyncSession = Depends(get_db),
                          _: User = Depends(require_admin)):
    name = data.name.strip()
    if not name or len(name) > 50:
        raise HTTPException(400, "分类名需为 1-50 字符")
    slug = data.slug.strip() or _slugify(name)
    await _check_dup(db, name=name, slug=slug)
    cat = Category(name=name, slug=slug, description=data.description.strip() or None)
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return {"message": "分类已创建", "category": cat.to_dict()}


@router.put("/categories/{category_id}")
async def update_category(category_id: int, data: CategoryUpdate,
                          db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    cat = await db.get(Category, category_id)
    if not cat:
        raise HTTPException(404, "分类不存在")
    new_name = data.name.strip() if data.name is not None else None
    new_slug = data.slug.strip() if data.slug is not None else None
    if new_name is not None and (not new_name or len(new_name) > 50):
        raise HTTPException(400, "分类名需为 1-50 字符")
    await _check_dup(db, name=new_name, slug=new_slug, exclude_id=category_id)
    if new_name:
        cat.name = new_name
    if new_slug:
        cat.slug = new_slug
    if data.description is not None:
        cat.description = data.description.strip() or None
    await db.commit()
    await db.refresh(cat)
    return {"message": "分类已更新", "category": cat.to_dict()}


@router.delete("/categories/{category_id}")
async def delete_category(category_id: int, db: AsyncSession = Depends(get_db),
                          _: User = Depends(require_admin)):
    cat = await db.get(Category, category_id)
    if not cat:
        raise HTTPException(404, "分类不存在")
    # 删除分类后，其下视频 category_id 置空（FK ondelete=SET NULL）
    await db.delete(cat)
    await db.commit()
    return {"message": "分类已删除"}

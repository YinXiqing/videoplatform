from typing import AsyncGenerator
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jwt import PyJWTError as JWTError
import jwt
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import cachetools
from app.database import AsyncSessionLocal
from app.models import User
from config import settings

bearer = HTTPBearer(auto_error=False)

# Token 黑名单：logout 后 token 在有效期内加入黑名单
_revoked_tokens = cachetools.TTLCache(maxsize=10000, ttl=settings.JWT_EXPIRE_HOURS * 3600)


def revoke_token(token: str):
    _revoked_tokens[token] = True


def _is_revoked(token: str) -> bool:
    return token in _revoked_tokens

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session

def get_token_from_request(request: Request, credentials: HTTPAuthorizationCredentials | None) -> str | None:
    """从 cookie 或 Authorization header 获取 token"""
    if credentials:
        return credentials.credentials
    return request.cookies.get("access_token")

async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = get_token_from_request(request, credentials)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    if _is_revoked(token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token revoked")

    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        user_id: int = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user = await db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user

async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user

async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    token = get_token_from_request(request, credentials)
    if not token or _is_revoked(token):
        return None
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        return None
    user = await db.get(User, user_id)
    return user if user and user.is_active else None

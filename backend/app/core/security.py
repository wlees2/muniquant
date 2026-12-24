from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_token(username: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.jwt_expire_days)
    return jwt.encode({"sub": username, "exp": expire}, settings.jwt_secret_key, algorithm="HS256")


def create_demo_token() -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=1)
    return jwt.encode({"demo": True, "exp": expire}, settings.jwt_secret_key, algorithm="HS256")


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
    except JWTError:
        return {}


async def require_auth(request: Request, db: AsyncSession = Depends(get_db)):
    from app.models.auth import User

    token = request.cookies.get("ff_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    payload = decode_token(token)
    if payload.get("demo") and settings.demo_enabled:
        visitor = User(username="demo", is_active=True, is_admin=False)
        visitor.is_demo = True
        return visitor

    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    result = await db.execute(
        select(User).where(User.username == username, User.is_active == True)  # noqa: E712
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return user


async def require_account(user=Depends(require_auth)):
    """A real login, not a demo visitor."""
    if user.is_demo:
        raise HTTPException(status_code=403, detail="Not available in the demo")
    return user


async def require_admin(user=Depends(require_auth)):
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

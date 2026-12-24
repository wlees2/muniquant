from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, require_admin
from app.database import get_db
from app.models.auth import User

router = APIRouter(prefix="/admin", tags=["admin"])


class CreateUserBody(BaseModel):
    username: str
    password: str
    is_admin: bool = False


class UserOut(BaseModel):
    id: int
    username: str
    is_active: bool
    is_admin: bool
    created_at: str

    model_config = {"from_attributes": True}


@router.get("/users", response_model=list[UserOut])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    result = await db.execute(select(User).order_by(User.created_at))
    users = result.scalars().all()
    return [
        UserOut(
            id=u.id,
            username=u.username,
            is_active=u.is_active,
            is_admin=u.is_admin,
            created_at=u.created_at.strftime("%Y-%m-%d") if u.created_at else "",
        )
        for u in users
    ]


@router.post("/users", status_code=201)
async def create_user(
    body: CreateUserBody,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    existing = await db.execute(select(User).where(User.username == body.username))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Username already exists")
    db.add(User(
        username=body.username,
        hashed_password=hash_password(body.password),
        is_admin=body.is_admin,
    ))
    await db.commit()
    return {"message": "created"}


@router.post("/users/{user_id}/disable")
async def disable_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current=Depends(require_admin),
):
    if user_id == current.id:
        raise HTTPException(status_code=400, detail="Cannot disable your own account")
    await db.execute(update(User).where(User.id == user_id).values(is_active=False))
    await db.commit()
    return {"message": "disabled"}


@router.post("/users/{user_id}/enable")
async def enable_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    await db.execute(update(User).where(User.id == user_id).values(is_active=True))
    await db.commit()
    return {"message": "enabled"}


@router.post("/users/{user_id}/reset-password")
async def reset_password(
    user_id: int,
    body: BaseModel,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    # body is just {"password": "..."}
    from pydantic import RootModel
    raise HTTPException(501, "Use the reset endpoint")


class ResetPasswordBody(BaseModel):
    password: str


@router.post("/users/{user_id}/password")
async def set_password(
    user_id: int,
    body: ResetPasswordBody,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.hashed_password = hash_password(body.password)
    await db.commit()
    return {"message": "password updated"}

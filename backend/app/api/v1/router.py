from fastapi import APIRouter, Depends

from app.api.v1.endpoints import admin, auth, chat, signals
from app.core.security import require_auth

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(signals.router, dependencies=[Depends(require_auth)])
api_router.include_router(chat.router, dependencies=[Depends(require_auth)])
api_router.include_router(admin.router)

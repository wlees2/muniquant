import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_demo_token, create_token, require_admin, require_auth, verify_password
from app.database import get_db
from app.models.auth import LoginEvent, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


# Failed logins per client IP, in memory (one server process). Counting by IP and
# not by username means nobody can lock an account by guessing at it.
MAX_FAILURES, FAILURE_WINDOW = 10, 15 * 60
_failures: dict[str, deque] = defaultdict(deque)


def _recent_failures(ip: str) -> int:
    cutoff = time.monotonic() - FAILURE_WINDOW
    for key in [k for k, q in _failures.items() if not q or q[-1] < cutoff]:
        del _failures[key]
    q = _failures.get(ip, ())
    while q and q[0] < cutoff:
        q.popleft()
    return len(q)


async def _dispatch_login_alert(username: str, ip: str | None, user_agent: str) -> None:
    """Fire the login_alert workflow — it emails via GitHub issue notification.

    The workflow dedupes per username, so repeat logins stay silent.
    """
    from app.config import settings

    if not settings.github_dispatch_token:
        return
    url = f"https://api.github.com/repos/{settings.github_repo}/actions/workflows/login_alert.yml/dispatches"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {settings.github_dispatch_token}",
                    "Accept": "application/vnd.github+json",
                },
                json={
                    "ref": "main",
                    "inputs": {
                        "username": username,
                        "ip": ip or "unknown",
                        "user_agent": user_agent[:200],
                        "time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                    },
                },
            )
        if resp.status_code != 204:
            logger.error("Login alert dispatch failed: HTTP %s — %s", resp.status_code, resp.text[:200])
    except Exception:
        logger.exception("Login alert dispatch failed")


def _client_ip(request: Request) -> str | None:
    # Cloudflare-proxied: real client IP is in CF-Connecting-IP, not request.client
    forwarded = request.headers.get("x-forwarded-for", "")
    return (
        request.headers.get("cf-connecting-ip")
        or (forwarded.split(",")[0].strip() if forwarded else None)
        or (request.client.host if request.client else None)
    )


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    ip = _client_ip(request)
    if _recent_failures(ip or "unknown") >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many failed logins. Try again later.")

    result = await db.execute(select(User).where(User.username == form_data.username))
    user = result.scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.hashed_password):
        _failures[ip or "unknown"].append(time.monotonic())
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    user_agent = (request.headers.get("user-agent") or "")[:256]
    try:
        db.add(LoginEvent(username=user.username, ip=ip, user_agent=user_agent))
        await db.commit()
    except Exception:
        await db.rollback()

    if not user.is_admin:
        background_tasks.add_task(_dispatch_login_alert, user.username, ip, user_agent)

    token = create_token(user.username)
    from app.config import settings
    response.set_cookie(
        key="ff_token",
        value=token,
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        max_age=86400 * 7,
    )
    return {"message": "OK"}


@router.get("/options")
async def sign_in_options():
    """What the sign-in page should offer. Public."""
    from app.config import settings
    return {"demo": settings.demo_enabled}


@router.post("/demo")
async def start_demo(response: Response):
    """Read-only visit without an account. Public, so it touches no data."""
    from app.config import settings
    if not settings.demo_enabled:
        raise HTTPException(status_code=404, detail="The demo is not available")
    response.set_cookie(
        key="ff_token",
        value=create_demo_token(),
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        max_age=86400,
    )
    return {"message": "OK"}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("ff_token", samesite="lax")
    return {"message": "logged out"}


@router.get("/me")
async def me(current_user: User = Depends(require_auth)):
    return {"username": current_user.username, "is_admin": current_user.is_admin, "is_demo": current_user.is_demo}


@router.get("/logins")
async def recent_logins(
    limit: int = 100,
    username: str | None = None,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Recent login events, newest first — admin only."""
    query = select(LoginEvent)
    if username:
        query = query.where(LoginEvent.username == username)
    query = query.order_by(LoginEvent.created_at.desc()).limit(min(limit, 500))
    result = await db.execute(query)
    return [
        {
            "username": e.username,
            "ip": e.ip,
            "user_agent": e.user_agent,
            "at": e.created_at.isoformat(),
        }
        for e in result.scalars()
    ]

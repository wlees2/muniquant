import logging
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.config import settings
from app.database import AsyncSessionLocal, init_db
import app.models.signals       # noqa: F401
import app.models.auth          # noqa: F401

STATIC_DIR = Path(__file__).parent.parent / "static"

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _scheduled_daily_job():
    from app.jobs.daily import run_job
    async with AsyncSessionLocal() as db:
        result = await run_job(db)
        logger.info("Scheduled job result: %s", result)


async def _seed_admin():
    """Create default admin user on first deploy if no users exist."""
    import os
    from sqlalchemy import func, select
    from app.models.auth import User
    from app.core.security import hash_password

    username = os.environ.get("ADMIN_USERNAME", "admin")
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        return

    async with AsyncSessionLocal() as db:
        count = await db.execute(select(func.count(User.id)))
        if count.scalar_one() == 0:
            db.add(User(username=username, hashed_password=hash_password(password), is_admin=True))
            await db.commit()
            logger.info("Created default admin user: %s", username)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # An empty key would let anyone sign their own login token.
    if settings.app_env == "production" and not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY must be set in production")

    await init_db()
    await _seed_admin()

    # Daily data fetch is handled by GitHub Actions (bypasses CEFConnect IP block).
    # Railway scheduler is kept running for manual /run triggers only.
    scheduler.start()

    yield

    scheduler.shutdown()


app = FastAPI(
    title="MuniQuant",
    description="Municipal closed-end fund dislocation monitor.",
    version="0.4.0",
    lifespan=lifespan,
)

app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return PlainTextResponse("User-agent: *\nDisallow: /\n")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico():
    return Response(status_code=404)


# /assets served directly; all other non-API paths get index.html so React Router
# can handle client-side navigation on direct loads and refreshes.
app.mount("/assets", StaticFiles(directory=STATIC_DIR / "app" / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(full_path: str):
    # Reject dotfile probes (/.env, /.git, etc.) instead of serving the SPA
    if full_path.startswith(".") or "/." in full_path:
        from fastapi.responses import Response
        return Response(status_code=404)
    return FileResponse(STATIC_DIR / "app" / "index.html")

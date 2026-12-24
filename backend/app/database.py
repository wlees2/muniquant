import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=1800,
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    # Railway's private-network DNS can lag container boot by a few seconds;
    # connecting immediately fails with gaierror and crash-loops the deploy.
    for attempt in range(1, 11):
        try:
            async with engine.connect():
                pass
            break
        except Exception as exc:
            if attempt == 10:
                raise
            logger.warning("DB not reachable yet (attempt %d/10): %s — retrying in 3s", attempt, exc)
            await asyncio.sleep(3)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # The upgrades below bring older Postgres databases up to date. A local
        # SQLite file is created from the current models, so it needs none.
        if conn.dialect.name != "postgresql":
            return

        await conn.execute(text(
            "ALTER TABLE cef_snapshots ADD COLUMN IF NOT EXISTS volume BIGINT"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS distribution_frequency VARCHAR(20)"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS last_distribution_amount FLOAT"
        ))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS distribution_history (
                id SERIAL PRIMARY KEY,
                ticker VARCHAR(10) NOT NULL,
                ex_date DATE NOT NULL,
                amount FLOAT,
                frequency VARCHAR(20),
                created_at TIMESTAMP DEFAULT NOW(),
                CONSTRAINT uq_dist_exdate UNIQUE (ticker, ex_date)
            )
        """))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_dist_history_ticker ON distribution_history(ticker)"
        ))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_dist_history_ex_date ON distribution_history(ex_date)"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS unii_per_share FLOAT"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS coverage_ratio FLOAT"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS unii_as_of DATE"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS leverage_ratio FLOAT"
        ))
        await conn.execute(text(
            "ALTER TABLE fund_metadata ADD COLUMN IF NOT EXISTS leverage_as_of DATE"
        ))
        await conn.execute(text(
            "ALTER TABLE alerts ADD COLUMN IF NOT EXISTS severity VARCHAR(16)"
        ))
        await conn.execute(text(
            "ALTER TABLE alerts ADD COLUMN IF NOT EXISTS context TEXT"
        ))

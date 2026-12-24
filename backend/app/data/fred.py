"""FRED (St. Louis Fed) benchmark yield fetch.

Runs server-side on Railway — unlike CEFConnect, FRED does not block
datacenter IPs. Used by the residual fair-value model for TEY-spread math.
"""

import logging
from datetime import date, timedelta

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.signals import BenchmarkYield

logger = logging.getLogger(__name__)

# 10Y Treasury constant maturity: daily and gap-free. FRED's muni-specific
# series are weekly with revision lag, which is worse for a daily residual.
BENCHMARK_SERIES = "DGS10"

_FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


async def fetch_series(series_id: str, start: date) -> list[tuple[date, float]]:
    """Fetch (obs_date, value) pairs for a FRED series from `start` onward."""
    params = {
        "series_id": series_id,
        "api_key": settings.fred_api_key,
        "file_type": "json",
        "observation_start": start.isoformat(),
    }
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(_FRED_URL, params=params)
        resp.raise_for_status()
        observations = resp.json().get("observations", [])

    out = []
    for obs in observations:
        if obs.get("value") in (None, "", "."):  # "." = market holiday
            continue
        out.append((date.fromisoformat(obs["date"]), float(obs["value"])))
    return out


async def refresh_benchmark(db: AsyncSession) -> int:
    """Upsert the last 120 days of the benchmark series. No-op without an API key."""
    if not settings.fred_api_key:
        logger.info("FRED_API_KEY not set — skipping benchmark refresh")
        return 0

    rows = await fetch_series(BENCHMARK_SERIES, date.today() - timedelta(days=120))
    for obs_date, value in rows:
        stmt = (
            pg_insert(BenchmarkYield)
            .values(series_id=BENCHMARK_SERIES, obs_date=obs_date, value=value)
            .on_conflict_do_update(
                index_elements=["series_id", "obs_date"],
                set_={"value": value},
            )
        )
        await db.execute(stmt)
    await db.commit()
    return len(rows)

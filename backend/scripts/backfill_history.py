"""
Backfill CEF snapshot history from CEFConnect's pricing history API.
Pulls up to 1Y of daily price/NAV/discount data and inserts missing records.

Usage:
    python scripts/backfill_history.py
"""

import asyncio
import sys
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.database import AsyncSessionLocal, engine
import app.models.signals  # noqa: F401 — ensures tables exist
from app.models.signals import CEFSnapshot
from app.data.cef import CEF_UNIVERSE

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://www.cefconnect.com/",
    "X-Requested-With": "XMLHttpRequest",
}


def fetch_history(ticker: str, period: str = "1Y") -> list[dict]:
    url = f"https://www.cefconnect.com/api/v3/pricinghistory/{ticker}/{period}"
    with httpx.Client(timeout=20, headers=_HEADERS) as client:
        resp = client.get(url)
        resp.raise_for_status()
        rows = resp.json()["Data"]["PriceHistory"]
    results = []
    for row in rows:
        d = row.get("DataDateJs")  # "2025/04/28"
        if not d:
            continue
        try:
            snap_date = date.fromisoformat(d.replace("/", "-"))
        except ValueError:
            continue
        price = row.get("Data")
        nav = row.get("NAVData")
        disc = row.get("DiscountData")
        if price is None or nav is None:
            continue
        results.append({
            "snapshot_date": snap_date,
            "market_price": float(price),
            "nav": float(nav),
            "discount_pct": float(disc) if disc is not None else None,
        })
    return results


async def backfill():
    from app.database import Base
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    total_inserted = 0
    async with AsyncSessionLocal() as session:
        for ticker, info in CEF_UNIVERSE.items():
            state = info["state"]
            print(f"Fetching {ticker} ({state})...", end=" ", flush=True)
            try:
                rows = fetch_history(ticker)
            except Exception as e:
                print(f"FAILED: {e}")
                continue

            inserted = 0
            for row in rows:
                stmt = (
                    sqlite_insert(CEFSnapshot)
                    .values(
                        ticker=ticker,
                        state=state,
                        snapshot_date=row["snapshot_date"],
                        market_price=row["market_price"],
                        nav=row["nav"],
                        discount_pct=row["discount_pct"],
                    )
                    .on_conflict_do_nothing(index_elements=["ticker", "snapshot_date"])
                )
                result = await session.execute(stmt)
                inserted += result.rowcount

            await session.commit()
            print(f"{len(rows)} records available, {inserted} new inserted")
            total_inserted += inserted

    print(f"\nDone. Total new snapshots inserted: {total_inserted}")


if __name__ == "__main__":
    asyncio.run(backfill())

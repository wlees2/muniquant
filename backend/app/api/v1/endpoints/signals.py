import logging
from datetime import date, timedelta

import httpx
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_admin
from app.data.cef import CEF_UNIVERSE
from app.database import get_db
from app.ml.signal import (
    LIQUIDITY_DOLLAR_FLOOR,
    LONG_LOOKBACK_DAYS,
    LOOKBACK_DAYS,
    MIN_HISTORY,
    MIN_HISTORY_LONG,
    PEER_OUTLIER_SD,
)
from app.models.auth import User
from app.models.signals import Alert, CEFSnapshot, DiscountResidual, DistributionHistory, FundMetadata
from app.schemas.signals import AlertOut, CEFSnapshotOut, DistHistoryOut, DistSustainabilityItem, FundFlowItem, FundOverviewItem, FundStats, PeriodReturns, ReturnsItem, TEYItem
from app.utils.validation import validate_snapshot

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/signals", tags=["signals"])


@router.get("/overview", response_model=list[FundOverviewItem])
async def fund_overview(db: AsyncSession = Depends(get_db)):
    """Current state of all tracked funds: latest snapshot + 52-week Z-score stats."""
    cutoff = date.today() - timedelta(days=LOOKBACK_DAYS)
    items = []

    # One bulk query for recent volumes (liquidity flag) — the per-ticker loop
    # below is already N+1, don't add to it.
    vol_result = await db.execute(
        select(CEFSnapshot.ticker, CEFSnapshot.snapshot_date, CEFSnapshot.volume)
        .where(CEFSnapshot.snapshot_date >= date.today() - timedelta(days=35))
        .where(CEFSnapshot.volume.is_not(None))
        .order_by(CEFSnapshot.ticker, CEFSnapshot.snapshot_date.desc())
    )
    volumes_by_ticker: dict[str, list[float]] = {}
    for t, _d, v in vol_result.all():
        volumes_by_ticker.setdefault(t, []).append(v)

    # Latest fair-value residual per ticker (recomputed after each daily push);
    # only rows from the last week count as current.
    resid_result = await db.execute(
        select(DiscountResidual)
        .where(DiscountResidual.snapshot_date >= date.today() - timedelta(days=7))
        .order_by(DiscountResidual.ticker, DiscountResidual.snapshot_date.desc())
    )
    residuals: dict[str, DiscountResidual] = {}
    for row in resid_result.scalars():
        residuals.setdefault(row.ticker, row)

    for ticker, info in CEF_UNIVERSE.items():
        snap_result = await db.execute(
            select(CEFSnapshot)
            .where(CEFSnapshot.ticker == ticker)
            .where(CEFSnapshot.market_price.is_not(None))
            .where(CEFSnapshot.nav.is_not(None))
            .order_by(CEFSnapshot.snapshot_date.desc())
            .limit(1)
        )
        snap = snap_result.scalar_one_or_none()

        # One query covers both windows: 3Y for the long z, filtered to 52w in
        # Python for the existing stats block.
        hist_result = await db.execute(
            select(CEFSnapshot.snapshot_date, CEFSnapshot.discount_pct)
            .where(CEFSnapshot.ticker == ticker)
            .where(CEFSnapshot.snapshot_date >= date.today() - timedelta(days=LONG_LOOKBACK_DAYS))
            .where(CEFSnapshot.discount_pct.is_not(None))
        )
        long_rows = hist_result.all()
        history = [d for dt, d in long_rows if dt >= cutoff]

        alert_count = await db.execute(
            select(func.count(Alert.id))
            .where(Alert.ticker == ticker)
            .where(Alert.acknowledged == False)  # noqa: E712
        )
        unacked = alert_count.scalar_one()

        stats = None
        if len(history) >= MIN_HISTORY:
            arr = np.array(history)
            mean = float(arr.mean())
            std = float(arr.std())
            zscore = None
            if snap and snap.discount_pct is not None and std > 0:
                zscore = round(float((snap.discount_pct - mean) / std), 4)
            stats = FundStats(
                mean_52w=round(mean, 4),
                std_52w=round(std, 4),
                min_52w=round(float(arr.min()), 4),
                max_52w=round(float(arr.max()), 4),
                zscore=zscore,
            )

        zscore_3y = None
        window_3y_years = None
        if len(long_rows) >= MIN_HISTORY_LONG and snap and snap.discount_pct is not None:
            long_arr = np.array([d for _dt, d in long_rows])
            long_std = float(long_arr.std())
            if long_std > 0:
                zscore_3y = round(float((snap.discount_pct - long_arr.mean()) / long_std), 4)
                dates = [dt for dt, _d in long_rows]
                window_3y_years = round((max(dates) - min(dates)).days / 365.25, 1)

        vols = volumes_by_ticker.get(ticker, [])
        prior = vols[1:21]  # up to 20 prior days, excluding today (fund-flow convention)
        avg_20d = float(np.mean(prior)) if prior else None
        dollar_vol = None
        if avg_20d is not None and snap and snap.market_price is not None:
            dollar_vol = round(avg_20d * snap.market_price, 0)

        resid = residuals.get(ticker)
        items.append(FundOverviewItem(
            ticker=ticker,
            state=info["state"],
            name=info["name"],
            manager=info["manager"],
            latest_date=snap.snapshot_date if snap else None,
            market_price=snap.market_price if snap else None,
            nav=snap.nav if snap else None,
            discount_pct=snap.discount_pct if snap else None,
            stats=stats,
            unacked_alerts=unacked,
            zscore_3y=zscore_3y,
            window_3y_years=window_3y_years,
            residual_pp=resid.residual_pp if resid else None,
            residual_z=resid.residual_z if resid else None,
            fitted_discount=resid.fitted_discount if resid else None,
            residual_asof=resid.snapshot_date if resid else None,
            residual_regressors=resid.regressors_used if resid else None,
            residual_imputed=resid.imputed_fields if resid else None,
            avg_20d_volume=int(avg_20d) if avg_20d is not None else None,
            avg_20d_dollar_volume=dollar_vol,
            thin_liquidity=dollar_vol is not None and dollar_vol < LIQUIDITY_DOLLAR_FLOOR,
        ))

    # Cross-sectional peer check on today's discounts: a fund way outside the
    # peer set is flagged for a data-quality look (stale/thin print) rather
    # than excluded — with 15 funds an outlier is often the real dislocation.
    discs = [i.discount_pct for i in items if i.discount_pct is not None]
    if len(discs) >= 8:
        peer_arr = np.array(discs)
        peer_mean, peer_std = float(peer_arr.mean()), float(peer_arr.std())
        if peer_std > 0:
            for item in items:
                if item.discount_pct is not None:
                    pz = round((item.discount_pct - peer_mean) / peer_std, 4)
                    item.peer_zscore = pz
                    item.peer_outlier = abs(pz) > PEER_OUTLIER_SD

    # Rank by residual: 1 = cheapest vs fair value
    ranked = sorted(
        (i for i in items if i.residual_pp is not None),
        key=lambda i: i.residual_pp,
    )
    for rank, item in enumerate(ranked, start=1):
        item.residual_rank = rank

    return items


@router.get("/snapshots", response_model=list[CEFSnapshotOut])
async def list_snapshots(
    ticker: str | None = Query(None),
    since: date | None = Query(None, description="Filter snapshots on or after this date"),
    limit: int = Query(90, le=500),
    db: AsyncSession = Depends(get_db),
):
    """Recent CEF price/NAV/discount snapshots."""
    stmt = select(CEFSnapshot).order_by(CEFSnapshot.snapshot_date.desc())
    if ticker:
        stmt = stmt.where(CEFSnapshot.ticker == ticker.upper())
    if since:
        stmt = stmt.where(CEFSnapshot.snapshot_date >= since)
    stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(
    ticker: str | None = Query(None),
    unacknowledged_only: bool = Query(False),
    limit: int = Query(50, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Dislocation alerts ordered newest first."""
    stmt = select(Alert).order_by(Alert.triggered_at.desc())
    if ticker:
        stmt = stmt.where(Alert.ticker == ticker.upper())
    if unacknowledged_only:
        stmt = stmt.where(Alert.acknowledged == False)  # noqa: E712
    stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/tey", response_model=list[TEYItem])
async def tax_equivalent_yield(db: AsyncSession = Depends(get_db)):
    """Current distribution rates + discount for all tracked funds. TEY math happens in the frontend."""
    items = []
    for ticker, info in CEF_UNIVERSE.items():
        # Latest snapshot
        snap_result = await db.execute(
            select(CEFSnapshot)
            .where(CEFSnapshot.ticker == ticker)
            .where(CEFSnapshot.market_price.is_not(None))
            .order_by(CEFSnapshot.snapshot_date.desc())
            .limit(1)
        )
        snap = snap_result.scalar_one_or_none()

        # Fund metadata (distribution rate)
        meta_result = await db.execute(
            select(FundMetadata).where(FundMetadata.ticker == ticker)
        )
        fund_meta = meta_result.scalar_one_or_none()

        items.append(TEYItem(
            ticker=ticker,
            name=info["name"],
            state=info["state"],
            manager=info["manager"],
            distribution_rate_pct=fund_meta.distribution_rate_pct if fund_meta else None,
            discount_pct=snap.discount_pct if snap else None,
            latest_date=snap.snapshot_date if snap else None,
        ))
    return items


@router.get("/returns", response_model=list[ReturnsItem])
async def fund_returns(db: AsyncSession = Depends(get_db)):
    """Multi-period price/NAV returns and 52-week ranges for all tracked funds."""
    cutoff = date.today() - timedelta(days=370)
    items = []

    def _find_prior(rows, days):
        target = date.today() - timedelta(days=days)
        for r in rows:
            if r[0] <= target:
                return r
        return None

    def _period(rows, days, dists):
        if not rows:
            return PeriodReturns(price_return=None, nav_return=None, discount_change=None)
        curr = rows[0]
        prior = _find_prior(rows, days)
        if prior is None:
            return PeriodReturns(price_return=None, nav_return=None, discount_change=None)
        # Distributions with ex-date inside the window (exclusive of the start
        # date: the prior close already reflects anything that went ex earlier).
        dist_sum = sum(amt for ex, amt in dists if prior[0] < ex <= curr[0] and amt is not None)
        pr = round((curr[1] - prior[1]) / prior[1] * 100, 2) if prior[1] else None
        nr = round((curr[2] - prior[2]) / prior[2] * 100, 2) if prior[2] else None
        ptr = round((curr[1] - prior[1] + dist_sum) / prior[1] * 100, 2) if prior[1] else None
        ntr = round((curr[2] - prior[2] + dist_sum) / prior[2] * 100, 2) if prior[2] else None
        dc = round(curr[3] - prior[3], 4) if curr[3] is not None and prior[3] is not None else None
        return PeriodReturns(price_return=pr, nav_return=nr, price_total_return=ptr, nav_total_return=ntr, discount_change=dc)

    for ticker, info in CEF_UNIVERSE.items():
        result = await db.execute(
            select(CEFSnapshot.snapshot_date, CEFSnapshot.market_price, CEFSnapshot.nav, CEFSnapshot.discount_pct)
            .where(CEFSnapshot.ticker == ticker)
            .where(CEFSnapshot.snapshot_date >= cutoff)
            .where(CEFSnapshot.market_price.is_not(None))
            .where(CEFSnapshot.nav.is_not(None))
            .order_by(CEFSnapshot.snapshot_date.desc())
        )
        rows = result.all()

        dist_result = await db.execute(
            select(DistributionHistory.ex_date, DistributionHistory.amount)
            .where(DistributionHistory.ticker == ticker)
            .where(DistributionHistory.ex_date >= cutoff)
        )
        dists = dist_result.all()

        if not rows:
            empty = PeriodReturns(price_return=None, nav_return=None, discount_change=None)
            items.append(ReturnsItem(
                ticker=ticker, name=info["name"], state=info["state"],
                latest_date=None, market_price=None, nav=None, discount_pct=None,
                w1=empty, m1=empty, m3=empty, y1=empty,
                price_52w_high=None, price_52w_low=None,
                nav_52w_high=None, nav_52w_low=None,
                discount_52w_high=None, discount_52w_low=None,
            ))
            continue

        curr = rows[0]
        prices = [r[1] for r in rows if r[1] is not None]
        navs = [r[2] for r in rows if r[2] is not None]
        discs = [r[3] for r in rows if r[3] is not None]

        items.append(ReturnsItem(
            ticker=ticker, name=info["name"], state=info["state"],
            latest_date=curr[0],
            market_price=curr[1], nav=curr[2], discount_pct=curr[3],
            w1=_period(rows, 7, dists),
            m1=_period(rows, 30, dists),
            m3=_period(rows, 90, dists),
            y1=_period(rows, 365, dists),
            price_52w_high=round(max(prices), 4) if prices else None,
            price_52w_low=round(min(prices), 4) if prices else None,
            nav_52w_high=round(max(navs), 4) if navs else None,
            nav_52w_low=round(min(navs), 4) if navs else None,
            discount_52w_high=round(max(discs), 4) if discs else None,
            discount_52w_low=round(min(discs), 4) if discs else None,
        ))

    return sorted(items, key=lambda x: x.m1.price_return if x.m1.price_return is not None else float('-inf'), reverse=True)


@router.get("/fund-flow", response_model=list[FundFlowItem])
async def fund_flow(db: AsyncSession = Depends(get_db)):
    """Per-fund volume vs 20-day average. Ratio >= 2.0 flagged as a spike."""
    lookback = date.today() - timedelta(days=35)
    items = []

    for ticker, info in CEF_UNIVERSE.items():
        vol_result = await db.execute(
            select(CEFSnapshot.snapshot_date, CEFSnapshot.volume, CEFSnapshot.market_price)
            .where(CEFSnapshot.ticker == ticker)
            .where(CEFSnapshot.snapshot_date >= lookback)
            .where(CEFSnapshot.volume.is_not(None))
            .order_by(CEFSnapshot.snapshot_date.desc())
        )
        rows = vol_result.all()

        if not rows:
            items.append(FundFlowItem(
                ticker=ticker, name=info["name"], state=info["state"],
                latest_date=None, latest_volume=None, avg_20d_volume=None,
                volume_ratio=None, spike=False, data_days=0,
            ))
            continue

        volumes = [r[1] for r in rows]
        # Dollar turnover: each day's volume × that day's close, so the average
        # reflects actual money changing hands rather than latest price × shares.
        dollar_vols = [r[1] * r[2] if r[2] is not None else None for r in rows]
        latest_volume = volumes[0]
        latest_date = rows[0][0]
        prior = volumes[1:21]  # up to 20 prior days, excluding today
        avg_20d = float(np.mean(prior)) if prior else None
        prior_dollars = [d for d in dollar_vols[1:21] if d is not None]
        avg_20d_dollar = float(np.mean(prior_dollars)) if prior_dollars else None
        ratio = round(latest_volume / avg_20d, 2) if avg_20d and avg_20d > 0 else None

        items.append(FundFlowItem(
            ticker=ticker, name=info["name"], state=info["state"],
            latest_date=latest_date,
            latest_volume=int(latest_volume),
            avg_20d_volume=int(avg_20d) if avg_20d is not None else None,
            latest_dollar_volume=round(dollar_vols[0], 0) if dollar_vols[0] is not None else None,
            avg_20d_dollar_volume=round(avg_20d_dollar, 0) if avg_20d_dollar is not None else None,
            volume_ratio=ratio,
            spike=ratio is not None and ratio >= 2.0,
            data_days=len(volumes),
        ))

    return sorted(items, key=lambda x: x.volume_ratio or 0, reverse=True)


@router.get("/distribution-sustainability", response_model=list[DistSustainabilityItem])
async def distribution_sustainability(db: AsyncSession = Depends(get_db)):
    """Distribution history, frequency, trend, and annual total for all tracked funds."""
    cutoff_12m = date.today() - timedelta(days=366)
    cutoff_13m = date.today() - timedelta(days=396)
    items = []

    for ticker, info in CEF_UNIVERSE.items():
        meta_result = await db.execute(
            select(FundMetadata).where(FundMetadata.ticker == ticker)
        )
        meta = meta_result.scalar_one_or_none()

        hist_result = await db.execute(
            select(DistributionHistory)
            .where(DistributionHistory.ticker == ticker)
            .where(DistributionHistory.ex_date >= cutoff_13m)
            .order_by(DistributionHistory.ex_date.desc())
        )
        history = hist_result.scalars().all()

        history_12m = [h for h in history if h.ex_date >= cutoff_12m]
        amounts = [h.amount for h in history if h.amount is not None]

        # Trend: compare most recent amount to the oldest in window
        trend = None
        if len(amounts) >= 2:
            if amounts[0] > amounts[-1] * 1.005:
                trend = "raised"
            elif amounts[0] < amounts[-1] * 0.995:
                trend = "cut"
            else:
                trend = "stable"

        annual_total = round(sum(h.amount for h in history_12m if h.amount), 4) if history_12m else None

        items.append(DistSustainabilityItem(
            ticker=ticker,
            name=info["name"],
            state=info["state"],
            distribution_rate_pct=meta.distribution_rate_pct if meta else None,
            distribution_frequency=meta.distribution_frequency if meta else None,
            last_distribution_amount=meta.last_distribution_amount if meta else None,
            last_ex_date=history[0].ex_date if history else None,
            trend=trend,
            annual_total=annual_total,
            dist_count_12m=len(history_12m),
            unii_per_share=meta.unii_per_share if meta else None,
            coverage_ratio=meta.coverage_ratio if meta else None,
            unii_as_of=meta.unii_as_of if meta else None,
            leverage_ratio=meta.leverage_ratio if meta else None,
            leverage_as_of=meta.leverage_as_of if meta else None,
            recent_history=[DistHistoryOut.model_validate(h) for h in history_12m],
        ))

    return sorted(items, key=lambda x: (x.trend != "cut", x.dist_count_12m == 0, x.ticker))


class DistHistoryIn(BaseModel):
    ticker: str
    ex_date: date
    amount: float | None
    frequency: str | None


@router.post("/distribution-history/bulk", dependencies=[Depends(require_admin)])
async def bulk_upsert_distribution_history(
    rows: list[DistHistoryIn],
    db: AsyncSession = Depends(get_db),
):
    """Bulk upsert distribution history rows — admin only."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    inserted = skipped = 0
    for r in rows:
        stmt = (
            pg_insert(DistributionHistory)
            .values(ticker=r.ticker, ex_date=r.ex_date, amount=r.amount, frequency=r.frequency)
            .on_conflict_do_update(
                index_elements=["ticker", "ex_date"],
                set_={"amount": r.amount, "frequency": r.frequency},
            )
        )
        result = await db.execute(stmt)
        inserted += result.rowcount
    await db.commit()
    return {"inserted": inserted, "skipped": skipped}


class DistMetadataIn(BaseModel):
    ticker: str
    distribution_frequency: str | None
    last_distribution_amount: float | None


@router.post("/fund-metadata/sustainability", dependencies=[Depends(require_admin)])
async def upsert_dist_metadata(
    items: list[DistMetadataIn],
    db: AsyncSession = Depends(get_db),
):
    """Upsert distribution frequency and last amount into fund_metadata — admin only."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    updated = 0
    for item in items:
        stmt = (
            pg_insert(FundMetadata)
            .values(
                ticker=item.ticker,
                distribution_frequency=item.distribution_frequency,
                last_distribution_amount=item.last_distribution_amount,
            )
            .on_conflict_do_update(
                index_elements=["ticker"],
                set_={
                    "distribution_frequency": item.distribution_frequency,
                    "last_distribution_amount": item.last_distribution_amount,
                    "updated_at": func.now(),
                },
            )
        )
        await db.execute(stmt)
        updated += 1
    await db.commit()
    return {"updated": updated}


class UNIIMetadataIn(BaseModel):
    ticker: str
    unii_per_share: float | None
    coverage_ratio: float | None
    unii_as_of: date | None


@router.post("/fund-metadata/unii", dependencies=[Depends(require_admin)])
async def upsert_unii_metadata(
    items: list[UNIIMetadataIn],
    db: AsyncSession = Depends(get_db),
):
    """Upsert UNII per share and coverage ratio from N-CSR filings — admin only."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    updated = 0
    for item in items:
        stmt = (
            pg_insert(FundMetadata)
            .values(
                ticker=item.ticker,
                unii_per_share=item.unii_per_share,
                coverage_ratio=item.coverage_ratio,
                unii_as_of=item.unii_as_of,
            )
            .on_conflict_do_update(
                index_elements=["ticker"],
                set_={
                    "unii_per_share": item.unii_per_share,
                    "coverage_ratio": item.coverage_ratio,
                    "unii_as_of": item.unii_as_of,
                    "updated_at": func.now(),
                },
            )
        )
        await db.execute(stmt)
        updated += 1
    await db.commit()
    return {"updated": updated}


class LeverageMetadataIn(BaseModel):
    ticker: str
    leverage_ratio: float | None
    leverage_as_of: date | None


@router.post("/fund-metadata/leverage", dependencies=[Depends(require_admin)])
async def upsert_leverage_metadata(
    items: list[LeverageMetadataIn],
    db: AsyncSession = Depends(get_db),
):
    """Upsert leverage ratio from N-PORT filings — admin only."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    updated = 0
    for item in items:
        stmt = (
            pg_insert(FundMetadata)
            .values(
                ticker=item.ticker,
                leverage_ratio=item.leverage_ratio,
                leverage_as_of=item.leverage_as_of,
            )
            .on_conflict_do_update(
                index_elements=["ticker"],
                set_={
                    "leverage_ratio": item.leverage_ratio,
                    "leverage_as_of": item.leverage_as_of,
                    "updated_at": func.now(),
                },
            )
        )
        await db.execute(stmt)
        updated += 1
    await db.commit()
    return {"updated": updated}


class DistributionRateIn(BaseModel):
    ticker: str
    distribution_rate_pct: float | None


@router.post("/distribution-rates", dependencies=[Depends(require_admin)])
async def bulk_upsert_distribution_rates(
    rates: list[DistributionRateIn],
    db: AsyncSession = Depends(get_db),
):
    """Bulk upsert distribution rates into fund_metadata — admin only."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy import func
    upserted = 0
    for r in rates:
        await db.execute(
            pg_insert(FundMetadata)
            .values(ticker=r.ticker, distribution_rate_pct=r.distribution_rate_pct)
            .on_conflict_do_update(
                index_elements=["ticker"],
                set_={"distribution_rate_pct": r.distribution_rate_pct, "updated_at": func.now()},
            )
        )
        upserted += 1
    await db.commit()
    return {"updated": upserted}


@router.post("/alerts/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge_alert(
    alert_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Mark an alert as reviewed."""
    await db.execute(
        update(Alert).where(Alert.id == alert_id).values(acknowledged=True)
    )
    await db.commit()
    result = await db.execute(select(Alert).where(Alert.id == alert_id))
    return result.scalar_one()


class AcknowledgeIn(BaseModel):
    ids: list[int]


@router.post("/alerts/acknowledge")
async def acknowledge_alerts(
    body: AcknowledgeIn,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Mark several alerts as reviewed.

    Takes ids so an alert that fires after the page loaded is not cleared unseen.
    """
    result = await db.execute(
        update(Alert)
        .where(Alert.id.in_(body.ids), Alert.acknowledged == False)  # noqa: E712
        .values(acknowledged=True)
    )
    await db.commit()
    return {"acknowledged": result.rowcount}


@router.post("/run")
async def run_daily_job(_: User = Depends(require_admin)):
    """Dispatch the GitHub Actions data push.

    CEFConnect blocks Railway's IP, so ingestion must run from Actions —
    fetching in-process hangs the event loop and writes nothing.
    """
    from app.config import settings

    if not settings.github_dispatch_token:
        raise HTTPException(
            status_code=503,
            detail="Refresh runs via GitHub Actions — set GITHUB_DISPATCH_TOKEN to enable this button.",
        )
    url = f"https://api.github.com/repos/{settings.github_repo}/actions/workflows/daily_push.yml/dispatches"
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {settings.github_dispatch_token}",
                "Accept": "application/vnd.github+json",
            },
            json={"ref": "main"},
        )
    if resp.status_code != 204:
        logger.error("Workflow dispatch failed: HTTP %s — %s", resp.status_code, resp.text[:200])
        raise HTTPException(status_code=502, detail=f"GitHub dispatch failed (HTTP {resp.status_code})")
    return {"dispatched": True}


class SnapshotIn(BaseModel):
    ticker: str
    state: str
    snapshot_date: date
    market_price: float | None
    nav: float | None
    discount_pct: float | None
    volume: int | None = None


@router.post("/snapshots/bulk")
async def bulk_upsert_snapshots(
    snapshots: list[SnapshotIn],
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Upsert a batch of snapshots — used for backfilling from local machine."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.data.cef import CEFQuote
    from app.data.fred import refresh_benchmark
    from app.ml.residual import compute_and_store_residuals
    from app.ml.signal import evaluate_and_alert

    inserted = 0
    skipped = 0
    latest: dict[str, SnapshotIn] = {}
    for s in snapshots:
        if not validate_snapshot(s.ticker, s.market_price, s.nav, s.discount_pct):
            skipped += 1
            continue
        data = s.model_dump()
        stmt = (
            pg_insert(CEFSnapshot)
            .values(**data)
            .on_conflict_do_update(
                index_elements=["ticker", "snapshot_date"],
                set_={"market_price": data["market_price"], "nav": data["nav"], "discount_pct": data["discount_pct"], "volume": data["volume"]},
            )
        )
        result = await db.execute(stmt)
        inserted += result.rowcount
        prev = latest.get(s.ticker)
        if prev is None or s.snapshot_date > prev.snapshot_date:
            latest[s.ticker] = s
    await db.commit()

    # Benchmark + residual model run before alerts so the composite alert
    # engine reads fresh fair-value residuals. Each step is isolated: a FRED
    # outage or a thin panel must never block ingestion.
    residuals_scored = 0
    try:
        await refresh_benchmark(db)
    except Exception:
        logger.exception("FRED benchmark refresh failed — ingestion unaffected")
    try:
        residuals_scored = await compute_and_store_residuals(db)
    except Exception:
        logger.exception("Residual model fit failed — ingestion unaffected")

    # Signal evaluation used to live in the in-process run_job pipeline, which
    # died when ingestion moved to GitHub Actions — evaluate here so alerts fire.
    alerts_fired = 0
    for s in latest.values():
        try:
            quote = CEFQuote(
                ticker=s.ticker,
                state=s.state,
                snapshot_date=s.snapshot_date,
                market_price=s.market_price,
                nav=s.nav,
                discount_pct=s.discount_pct,
                top_holdings=[],
                distribution_rate_pct=None,
            )
            if await evaluate_and_alert(quote, db):
                alerts_fired += 1
        except Exception:
            logger.exception("Signal evaluation failed for %s — ingestion unaffected", s.ticker)
    return {"inserted": inserted, "skipped": skipped, "alerts_fired": alerts_fired, "residuals_scored": residuals_scored}


@router.delete("/snapshots/nulls")
async def delete_null_snapshots(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Delete any snapshots with null price/NAV — cleans up rows written by failed Railway fetches."""
    result = await db.execute(
        delete(CEFSnapshot)
        .where(CEFSnapshot.market_price.is_(None))
        .where(CEFSnapshot.nav.is_(None))
    )
    await db.commit()
    return {"deleted": result.rowcount}

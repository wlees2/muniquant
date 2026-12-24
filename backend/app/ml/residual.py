"""Fair-value residual model.

Pooled OLS over the last 90 days: regress each fund-day's discount on
fundamentals, then score each fund by the residual at its latest snapshot.

    discount[i,t] ~ intercept
                  + tey_spread[i,t]   (dist_rate / (1 - TAX_RATE) - DGS10_t)
                  + coverage[i]       (FundMetadata.coverage_ratio)
                  + leverage[i]       (FundMetadata.leverage_ratio)
                  + log_volratio[i,t] (ln(volume / prior-20d mean))

The residual separates "unusual vs. its own history" (the z-score's job) from
"unusual vs. what fundamentals say it should trade at" — a fund can be 2σ wide
on its own history yet exactly where weak coverage and high leverage put it.

Statistical honesty: with near-static fundamentals this is effectively a
cross-sectional regression with noise-averaging over the window. Errors are
heavily autocorrelated within fund, so R²/t-stats are meaningless — the
deliverable is the residual RANKING only, and we deliberately persist neither.
With only ~15 funds, a genuinely mispriced fund also drags the fit toward
itself, ATTENUATING its own residual (synthetic test: a -3pp shock surfaces
as ~-1.5pp). Ranking and sign are robust; treat the pp magnitude as a floor.
"""

import logging
import math
from datetime import date, timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.fred import BENCHMARK_SERIES
from app.models.signals import BenchmarkYield, CEFSnapshot, DiscountResidual, FundMetadata

logger = logging.getLogger(__name__)

WINDOW_DAYS = 90
MIN_ROWS = 200        # pooled fund-days required to fit
MIN_FUNDS = 8         # distinct funds required to fit
TAX_RATE = 0.37       # top federal bracket for TEY-spread (TEY page stays user-selectable)
# Drop a regressor entirely if more than this many funds have no value for it
MAX_NULL_FUNDS = 5


async def compute_and_store_residuals(db: AsyncSession) -> int:
    """Fit the pooled model and upsert one residual row per fund. Returns funds scored."""
    cutoff = date.today() - timedelta(days=WINDOW_DAYS)

    snap_rows = (await db.execute(
        select(CEFSnapshot.ticker, CEFSnapshot.snapshot_date, CEFSnapshot.discount_pct, CEFSnapshot.volume)
        .where(CEFSnapshot.snapshot_date >= cutoff)
        .where(CEFSnapshot.discount_pct.is_not(None))
        .order_by(CEFSnapshot.ticker, CEFSnapshot.snapshot_date)
    )).all()

    meta = {m.ticker: m for m in (await db.execute(select(FundMetadata))).scalars()}

    bench_rows = (await db.execute(
        select(BenchmarkYield.obs_date, BenchmarkYield.value)
        .where(BenchmarkYield.series_id == BENCHMARK_SERIES)
        .where(BenchmarkYield.obs_date >= cutoff - timedelta(days=14))
        .order_by(BenchmarkYield.obs_date)
    )).all()

    tickers = sorted({r.ticker for r in snap_rows})
    if len(snap_rows) < MIN_ROWS or len(tickers) < MIN_FUNDS:
        logger.warning(
            "Residual fit skipped: %d rows / %d funds (need %d / %d)",
            len(snap_rows), len(tickers), MIN_ROWS, MIN_FUNDS,
        )
        return 0

    # Forward-fill the benchmark onto snapshot dates
    bench_by_date: dict[date, float] = {}
    if bench_rows:
        all_dates = sorted({r.snapshot_date for r in snap_rows})
        bi, last = 0, None
        for d in all_dates:
            while bi < len(bench_rows) and bench_rows[bi].obs_date <= d:
                last = bench_rows[bi].value
                bi += 1
            if last is not None:
                bench_by_date[d] = last

    # Static per-fund columns with null-handling: mean-impute, or drop the
    # column if too many funds are missing it.
    def static_column(getter, name: str, imputed: dict[str, set[str]]) -> dict[str, float] | None:
        values = {t: getter(meta[t]) for t in tickers if t in meta and getter(meta[t]) is not None}
        if len(tickers) - len(values) > MAX_NULL_FUNDS:
            return None
        if not values:
            return None
        fill = float(np.mean(list(values.values())))
        out = {}
        for t in tickers:
            if t in values:
                out[t] = values[t]
            else:
                out[t] = fill
                imputed.setdefault(t, set()).add(name)
        return out

    imputed: dict[str, set[str]] = {}
    dist_rate = static_column(lambda m: m.distribution_rate_pct, "dist_rate", imputed)
    coverage = static_column(lambda m: m.coverage_ratio, "coverage", imputed)
    leverage = static_column(lambda m: m.leverage_ratio, "leverage", imputed)

    # Prior-20d volume means per fund-day (rows are date-ordered per ticker)
    vol_hist: dict[str, list[float]] = {}
    volratio: dict[tuple[str, date], float] = {}
    for r in snap_rows:
        hist = vol_hist.setdefault(r.ticker, [])
        if r.volume is not None and hist:
            avg = float(np.mean(hist[-20:]))
            if avg > 0:
                volratio[(r.ticker, r.snapshot_date)] = math.log(r.volume / avg)
        if r.volume is not None:
            hist.append(float(r.volume))

    # Assemble the design matrix
    columns: list[tuple[str, callable]] = []
    if dist_rate is not None and bench_by_date:
        columns.append(("tey_spread", lambda r: dist_rate[r.ticker] / (1 - TAX_RATE) - bench_by_date[r.snapshot_date]))
    if coverage is not None:
        columns.append(("coverage", lambda r: coverage[r.ticker]))
    if leverage is not None:
        columns.append(("leverage", lambda r: leverage[r.ticker]))
    columns.append(("log_volratio", lambda r: volratio.get((r.ticker, r.snapshot_date), 0.0)))

    # If tey_spread is in the model, rows without a benchmark value can't be used
    if dist_rate is not None and bench_by_date:
        usable = [r for r in snap_rows if r.snapshot_date in bench_by_date]
    else:
        usable = list(snap_rows)
    if len(usable) < MIN_ROWS:
        logger.warning("Residual fit skipped: only %d usable rows after benchmark join", len(usable))
        return 0

    y = np.array([r.discount_pct for r in usable])
    raw_cols, names = [], []
    for name, fn in columns:
        col = np.array([fn(r) for r in usable])
        std = col.std()
        if std == 0:
            continue  # constant column carries no cross-sectional information
        raw_cols.append((col - col.mean()) / std)
        names.append(name)

    X = np.column_stack([np.ones(len(usable))] + raw_cols)
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    fitted = X @ beta
    resid = y - fitted
    resid_std = float(resid.std())

    regressors_used = ",".join(names) if names else "intercept_only"

    # Score each fund at its latest usable row
    latest_idx: dict[str, int] = {}
    for i, r in enumerate(usable):
        cur = latest_idx.get(r.ticker)
        if cur is None or r.snapshot_date > usable[cur].snapshot_date:
            latest_idx[r.ticker] = i

    scored = 0
    for ticker, i in latest_idx.items():
        r = usable[i]
        residual_pp = float(resid[i])
        stmt = (
            pg_insert(DiscountResidual)
            .values(
                ticker=ticker,
                snapshot_date=r.snapshot_date,
                discount_pct=float(y[i]),
                fitted_discount=round(float(fitted[i]), 4),
                residual_pp=round(residual_pp, 4),
                residual_z=round(residual_pp / resid_std, 4) if resid_std > 0 else None,
                n_rows_fit=len(usable),
                regressors_used=regressors_used,
                imputed_fields=",".join(sorted(imputed[ticker])) if ticker in imputed else None,
            )
            .on_conflict_do_update(
                index_elements=["ticker", "snapshot_date"],
                set_={
                    "discount_pct": float(y[i]),
                    "fitted_discount": round(float(fitted[i]), 4),
                    "residual_pp": round(residual_pp, 4),
                    "residual_z": round(residual_pp / resid_std, 4) if resid_std > 0 else None,
                    "n_rows_fit": len(usable),
                    "regressors_used": regressors_used,
                    "imputed_fields": ",".join(sorted(imputed[ticker])) if ticker in imputed else None,
                },
            )
        )
        await db.execute(stmt)
        scored += 1

    await db.commit()
    logger.info("Residual model: scored %d funds on %d rows [%s]", scored, len(usable), regressors_used)
    return scored

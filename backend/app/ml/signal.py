"""
Composite dislocation alert engine.

Entry trigger (persistence): the 52-week discount z-score must breach the
threshold on TWO consecutive snapshots — a single stale or thin print can move
a z-score without a real dislocation behind it.

Once triggered, the alert is enriched with every other metric the platform
tracks — fair-value residual, long-window z-score, volume flow, distribution
coverage and trend, leverage, filing sentiment, peer-set data quality — and
tiered by how many independent signals agree:

  high_conviction  |Z| >= 2.0, >= 2 confirmations, no cautions
  actionable       >= 2 confirmations, <= 1 caution
  watch            trigger met, anything else

A peer-set outlier (discount beyond +/-2 SD of the board) caps severity at
"watch": verify the print before trusting the number. The description reads
like a trade note; the full metric payload is stored as JSON in `context`.

Dedup: one open alert per ticker+type. A repeat evaluation that lands at a
HIGHER severity updates the open alert in place (escalation); same or lower
severity stays silent until the open alert is acknowledged.
"""

import json
import logging
from datetime import date, datetime, timedelta, timezone

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.cef import CEFQuote, CEF_UNIVERSE
from app.models.signals import Alert, CEFSnapshot, DiscountResidual, DistributionHistory, FundMetadata

logger = logging.getLogger(__name__)

ZSCORE_THRESHOLD = 1.5          # standard deviations before alerting (muni CEFs are low-vol)
LOOKBACK_DAYS    = 365          # 52-week rolling window
MIN_HISTORY      = 30           # minimum snapshots needed to compute Z-score

# Long window: catches trending discount regimes a 52-week z-score misreads as
# mean-reversion setups. Pre-1Y history is ~weekly (CEFConnect 5Y backfill), so
# the row count is lower than 3 years of daily data.
LONG_LOOKBACK_DAYS = 1095       # ~3 years
MIN_HISTORY_LONG   = 100        # minimum snapshots for the long-window z-score

# Below ~$250k/day average dollar volume, a single retail-size order can move
# the closing price, so discount readings on these funds may be print noise.
LIQUIDITY_DOLLAR_FLOOR = 250_000

# A fund whose discount sits beyond +/-2 peer standard deviations gets a
# data-quality flag: check for a stale or thin print before trusting the signal.
PEER_OUTLIER_SD = 2.0

HIGH_CONVICTION_Z   = 2.0       # |Z| for the top severity tier
RESIDUAL_CONFIRM_PP = 1.0       # fair-value residual that corroborates the dislocation
VOLUME_SPIKE_RATIO  = 2.0       # volume vs 20d avg that corroborates (flow leads price/NAV)

_SEVERITY_RANK = {None: 0, "watch": 1, "actionable": 2, "high_conviction": 3}


async def _load_history(ticker: str, db: AsyncSession) -> list[tuple[date, float]]:
    """(snapshot_date, discount_pct) rows over the long lookback, oldest first."""
    cutoff = date.today() - timedelta(days=LONG_LOOKBACK_DAYS)
    result = await db.execute(
        select(CEFSnapshot.snapshot_date, CEFSnapshot.discount_pct)
        .where(CEFSnapshot.ticker == ticker)
        .where(CEFSnapshot.snapshot_date >= cutoff)
        .where(CEFSnapshot.discount_pct.is_not(None))
        .order_by(CEFSnapshot.snapshot_date)
    )
    return [(r[0], r[1]) for r in result.all()]


def _zscore(value: float, history: list[float], min_history: int = MIN_HISTORY) -> float | None:
    if len(history) < min_history:
        return None
    arr = np.array(history)
    std = arr.std()
    if std == 0:
        return None
    return float((value - arr.mean()) / std)


def _dist_trend(amounts_newest_first: list[float]) -> str | None:
    """Same rule as the distribution-sustainability endpoint."""
    if len(amounts_newest_first) < 2:
        return None
    if amounts_newest_first[0] > amounts_newest_first[-1] * 1.005:
        return "raised"
    if amounts_newest_first[0] < amounts_newest_first[-1] * 0.995:
        return "cut"
    return "stable"


def _alert_type(z_t: float, z_prev: float | None, sentiment_score: float | None) -> str | None:
    """
    discount_wide     — discount unusually wide on 2 consecutive snapshots
    discount_narrow   — discount unusually narrow / premium on 2 consecutive snapshots
    fundamental_risk  — sentiment negative but discount not yet wide (filing-driven, no persistence)
    """
    if z_t <= -ZSCORE_THRESHOLD and z_prev is not None and z_prev <= -ZSCORE_THRESHOLD:
        return "discount_wide"
    if z_t >= ZSCORE_THRESHOLD and z_prev is not None and z_prev >= ZSCORE_THRESHOLD:
        return "discount_narrow"
    if sentiment_score is not None and sentiment_score < -0.4 and z_t > -1.0:
        return "fundamental_risk"
    return None


async def _gather_context(ticker: str, db: AsyncSession) -> dict:
    """Cross-metric context for a triggering ticker (runs per alert, not per fund)."""
    ctx: dict = {}

    resid_rows = (await db.execute(
        select(DiscountResidual)
        .where(DiscountResidual.snapshot_date >= date.today() - timedelta(days=7))
        .order_by(DiscountResidual.ticker, DiscountResidual.snapshot_date.desc())
    )).scalars().all()
    latest_resid: dict[str, DiscountResidual] = {}
    for row in resid_rows:
        latest_resid.setdefault(row.ticker, row)
    mine = latest_resid.get(ticker)
    if mine and mine.residual_pp is not None:
        ranked = sorted(latest_resid.values(), key=lambda r: r.residual_pp if r.residual_pp is not None else 0)
        ctx["residual_pp"] = mine.residual_pp
        ctx["residual_rank"] = next(i for i, r in enumerate(ranked, start=1) if r.ticker == ticker)
        ctx["residual_universe"] = len(ranked)
        ctx["fitted_discount"] = mine.fitted_discount

    vol_rows = (await db.execute(
        select(CEFSnapshot.volume, CEFSnapshot.market_price)
        .where(CEFSnapshot.ticker == ticker)
        .where(CEFSnapshot.snapshot_date >= date.today() - timedelta(days=35))
        .where(CEFSnapshot.volume.is_not(None))
        .order_by(CEFSnapshot.snapshot_date.desc())
    )).all()
    if vol_rows:
        volumes = [r[0] for r in vol_rows]
        prior = volumes[1:21]
        if prior:
            avg_20d = float(np.mean(prior))
            if avg_20d > 0:
                ctx["volume_ratio"] = round(volumes[0] / avg_20d, 2)
            price = vol_rows[0][1]
            if price is not None:
                ctx["thin_liquidity"] = avg_20d * price < LIQUIDITY_DOLLAR_FLOOR

    meta = (await db.execute(
        select(FundMetadata).where(FundMetadata.ticker == ticker)
    )).scalar_one_or_none()
    if meta:
        ctx["coverage_ratio"] = meta.coverage_ratio
        ctx["leverage_ratio"] = meta.leverage_ratio
        if meta.leverage_ratio and meta.leverage_ratio > 0:
            ctx["effective_leverage_pct"] = round((1 - 1 / meta.leverage_ratio) * 100, 1)

    amounts = [r[0] for r in (await db.execute(
        select(DistributionHistory.amount)
        .where(DistributionHistory.ticker == ticker)
        .where(DistributionHistory.ex_date >= date.today() - timedelta(days=396))
        .where(DistributionHistory.amount.is_not(None))
        .order_by(DistributionHistory.ex_date.desc())
    )).all()]
    ctx["dist_trend"] = _dist_trend(amounts)

    # Peer-set data-quality check on the latest discounts across the universe
    peer_rows = (await db.execute(
        select(CEFSnapshot.ticker, CEFSnapshot.discount_pct)
        .where(CEFSnapshot.snapshot_date >= date.today() - timedelta(days=7))
        .where(CEFSnapshot.discount_pct.is_not(None))
        .order_by(CEFSnapshot.ticker, CEFSnapshot.snapshot_date.desc())
    )).all()
    latest_disc: dict[str, float] = {}
    for t, d in peer_rows:
        latest_disc.setdefault(t, d)
    if ticker in latest_disc and len(latest_disc) >= 8:
        arr = np.array(list(latest_disc.values()))
        std = float(arr.std())
        if std > 0:
            pz = (latest_disc[ticker] - float(arr.mean())) / std
            ctx["peer_zscore"] = round(pz, 2)
            ctx["peer_outlier"] = abs(pz) > PEER_OUTLIER_SD

    return ctx


def _confirmations_and_cautions(atype: str, ctx: dict, sentiment: float | None) -> tuple[list[str], list[str]]:
    confirms: list[str] = []
    cautions: list[str] = []
    resid = ctx.get("residual_pp")
    volr = ctx.get("volume_ratio")
    z3y = ctx.get("zscore_3y")
    cov = ctx.get("coverage_ratio")
    trend = ctx.get("dist_trend")
    lev_pct = ctx.get("effective_leverage_pct")

    if atype == "discount_wide":
        if resid is not None and resid <= -RESIDUAL_CONFIRM_PP:
            confirms.append(f"{abs(resid):.1f}pp cheap vs fair value (#{ctx.get('residual_rank')}/{ctx.get('residual_universe')})")
        if volr is not None and volr >= VOLUME_SPIKE_RATIO:
            confirms.append(f"volume {volr:.1f}x 20d avg — flow confirms")
        if z3y is not None and z3y <= -ZSCORE_THRESHOLD:
            confirms.append(f"cheap on the 3Y window too (Z={z3y:+.2f})")
        if cov is not None and cov >= 1.0:
            confirms.append(f"coverage {cov:.2f}x — distribution earning its payout")
        if cov is not None and cov < 0.9:
            cautions.append(f"coverage {cov:.2f}x — cheap for a reason?")
        if trend == "cut":
            cautions.append("distribution was cut in the last year")
        if lev_pct is not None and lev_pct > 40:
            cautions.append(f"{lev_pct:.0f}% effective leverage")
        if sentiment is not None and sentiment < -0.2:
            cautions.append(f"negative filing sentiment ({sentiment:.2f})")
    elif atype == "discount_narrow":
        if resid is not None and resid >= RESIDUAL_CONFIRM_PP:
            confirms.append(f"{resid:.1f}pp rich vs fair value (#{ctx.get('residual_rank')}/{ctx.get('residual_universe')})")
        if volr is not None and volr >= VOLUME_SPIKE_RATIO:
            confirms.append(f"volume {volr:.1f}x 20d avg — flow confirms")
        if z3y is not None and z3y >= ZSCORE_THRESHOLD:
            confirms.append(f"rich on the 3Y window too (Z={z3y:+.2f})")
        if cov is not None and cov < 0.9:
            confirms.append(f"coverage {cov:.2f}x — premium not earned by the distribution")
        if trend == "cut":
            confirms.append("distribution was cut in the last year")

    if ctx.get("peer_outlier"):
        cautions.append("discount is a peer-set outlier — verify the print before acting")
    if ctx.get("thin_liquidity"):
        cautions.append("thin liquidity (<$250k/day) — closing print may be noise")

    return confirms, cautions


def _severity(atype: str, z_t: float, confirms: list[str], cautions: list[str], ctx: dict) -> str:
    if atype == "fundamental_risk":
        return "watch"
    if ctx.get("peer_outlier"):
        return "watch"  # data-quality cap
    if abs(z_t) >= HIGH_CONVICTION_Z and len(confirms) >= 2 and not cautions:
        return "high_conviction"
    if len(confirms) >= 2 and len(cautions) <= 1:
        return "actionable"
    return "watch"


def _describe(
    ticker: str, quote: CEFQuote, z_t: float, atype: str,
    sentiment: float | None, ctx: dict, confirms: list[str], cautions: list[str], severity: str,
) -> str:
    name = CEF_UNIVERSE[ticker]["name"]

    if atype == "fundamental_risk":
        return (
            f"{name} ({ticker}) at {quote.discount_pct:+.2f}% — discount within normal range "
            f"(Z={z_t:+.2f}) but filing sentiment is negative ({sentiment:.2f}). "
            f"Market may not yet have priced deteriorating fundamentals."
        )

    direction = "wide" if atype == "discount_wide" else "narrow"
    parts = [
        f"{name} ({ticker}) trading at {quote.discount_pct:+.2f}% "
        f"(Z={z_t:+.2f}, 2nd consecutive session beyond ±{ZSCORE_THRESHOLD}"
        + (f"; 3Y Z={ctx['zscore_3y']:+.2f}" if ctx.get("zscore_3y") is not None else "")
        + f") — discount unusually {direction}."
    ]
    if ctx.get("fitted_discount") is not None and ctx.get("residual_pp") is not None:
        parts.append(f"Model fair value {ctx['fitted_discount']:+.2f}% → {ctx['residual_pp']:+.1f}pp residual.")
    if confirms:
        parts.append("Confirms: " + "; ".join(confirms) + ".")
    if cautions:
        parts.append("Caution: " + "; ".join(cautions) + ".")
    parts.append(severity.upper().replace("_", " ") + ".")
    return " ".join(parts)


async def evaluate_and_alert(
    quote: CEFQuote,
    db: AsyncSession,
    sentiment_score: float | None = None,
) -> Alert | None:
    """
    Evaluate a fresh CEFQuote against history and the full metric board.
    Persists (or escalates) an Alert if a dislocation is confirmed.
    """
    if quote.discount_pct is None:
        return None

    rows = await _load_history(quote.ticker, db)
    cutoff_52w = date.today() - timedelta(days=LOOKBACK_DAYS)
    hist_52w = [d for dt, d in rows if dt >= cutoff_52w]

    z_t = _zscore(quote.discount_pct, hist_52w)
    if z_t is None:
        logger.info("%s: insufficient history (%d snapshots) — skipping signal", quote.ticker, len(hist_52w))
        return None

    # Previous snapshot's discount scored against the same 52w window. The
    # window includes today's row (just upserted), matching the z_t convention.
    z_prev = _zscore(hist_52w[-2], hist_52w) if len(hist_52w) >= 2 else None

    atype = _alert_type(z_t, z_prev, sentiment_score)
    if atype is None:
        if abs(z_t) >= ZSCORE_THRESHOLD:
            logger.info("%s: Z=%.2f breached but prior snapshot (Z=%s) did not — persistence gate holds",
                        quote.ticker, z_t, f"{z_prev:.2f}" if z_prev is not None else "n/a")
        else:
            logger.info("%s: Z=%.2f — within normal range, no alert", quote.ticker, z_t)
        return None

    ctx = await _gather_context(quote.ticker, db)
    long_hist = [d for _dt, d in rows]
    z_3y = _zscore(quote.discount_pct, long_hist, min_history=MIN_HISTORY_LONG)
    if z_3y is not None:
        ctx["zscore_3y"] = round(z_3y, 2)
    ctx["zscore_1y"] = round(z_t, 2)
    ctx["zscore_prev"] = round(z_prev, 2) if z_prev is not None else None
    ctx["sentiment"] = sentiment_score

    confirms, cautions = _confirmations_and_cautions(atype, ctx, sentiment_score)
    severity = _severity(atype, z_t, confirms, cautions, ctx)
    ctx["confirmations"] = confirms
    ctx["cautions"] = cautions

    description = _describe(quote.ticker, quote, z_t, atype, sentiment_score, ctx, confirms, cautions, severity)

    # One open alert per ticker+type. Escalate in place if severity rose;
    # otherwise stay silent until the open alert is acknowledged.
    existing = (await db.execute(
        select(Alert)
        .where(Alert.ticker == quote.ticker)
        .where(Alert.alert_type == atype)
        .where(Alert.acknowledged == False)  # noqa: E712
        .limit(1)
    )).scalar_one_or_none()

    if existing:
        if _SEVERITY_RANK[severity] > _SEVERITY_RANK[existing.severity]:
            logger.warning("ESCALATE %s | %s | %s -> %s", atype.upper(), quote.ticker, existing.severity, severity)
            existing.severity = severity
            existing.description = description
            existing.context = json.dumps(ctx)
            existing.discount_pct = quote.discount_pct
            existing.discount_zscore = z_t
            existing.sentiment_score = sentiment_score
            existing.triggered_at = datetime.now(timezone.utc).replace(tzinfo=None)
            await db.commit()
            await db.refresh(existing)
            return existing
        logger.info("%s: %s already open at %s — skipping duplicate", quote.ticker, atype, existing.severity)
        return None

    logger.warning("ALERT %s [%s] | %s | %s", atype.upper(), severity, quote.ticker, description)
    alert = Alert(
        ticker=quote.ticker,
        state=quote.state,
        alert_type=atype,
        discount_pct=quote.discount_pct,
        discount_zscore=z_t,
        sentiment_score=sentiment_score,
        description=description,
        severity=severity,
        context=json.dumps(ctx),
    )
    db.add(alert)
    await db.commit()
    await db.refresh(alert)
    return alert

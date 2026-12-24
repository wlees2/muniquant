"""
Daily pipeline orchestrator.

Steps per CEF ticker:
  1. Fetch market price + NAV + top holdings from CEFConnect → persist CEFSnapshot
  2. Build a holdings summary from CEFConnect data and run Claude sentiment
  3. Check EDGAR for any NEW N-PORT/N-CSR filings → persist + deeper analysis if found
  4. Run signal engine against today's snapshot → fire Alert if dislocated
"""

import json
import logging
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.cef import CEF_UNIVERSE, fetch_all_quotes
from app.data.sec_edgar import extract_filing_summary, get_recent_filings
from app.ml.sentiment import analyse_filing
from app.ml.signal import evaluate_and_alert
from app.models.signals import CEFSnapshot, FilingSentiment, FundMetadata, SECFiling
from app.schemas.signals import JobResult
from app.utils.validation import validate_snapshot

logger = logging.getLogger(__name__)


async def _upsert_snapshot(quote, db: AsyncSession) -> bool:
    """Persist today's snapshot, updating if already exists. Returns True if newly written."""
    if not validate_snapshot(quote.ticker, quote.market_price, quote.nav, quote.discount_pct):
        return False
    result = await db.execute(
        select(CEFSnapshot).where(
            CEFSnapshot.ticker == quote.ticker,
            CEFSnapshot.snapshot_date == quote.snapshot_date,
        )
    )
    snap = result.scalar_one_or_none()
    if snap is None:
        db.add(CEFSnapshot(
            ticker=quote.ticker,
            state=quote.state,
            snapshot_date=quote.snapshot_date,
            market_price=quote.market_price,
            nav=quote.nav,
            discount_pct=quote.discount_pct,
        ))
        await db.commit()
        return True
    else:
        snap.market_price = quote.market_price
        snap.nav = quote.nav
        snap.discount_pct = quote.discount_pct
        await db.commit()
        return False


async def _process_filings(ticker: str, db: AsyncSession) -> tuple[int, float | None]:
    """
    Fetch recent EDGAR filings, persist new ones, run sentiment on any with summaries.
    Returns (new_filing_count, latest_sentiment_score).
    """
    filings = get_recent_filings(ticker, limit=3)
    new_count = 0
    latest_sentiment: float | None = None

    for f in filings:
        existing = await db.execute(
            select(SECFiling).where(SECFiling.accession_number == f["accession_number"])
        )
        if existing.scalar_one_or_none():
            continue  # already processed

        # New filing — extract summary
        logger.info("New %s filing for %s: %s", f["form_type"], ticker, f["accession_number"])
        summary = extract_filing_summary(f)

        filing_row = SECFiling(
            ticker=ticker,
            cik=f["cik"],
            form_type=f["form_type"],
            filed_date=f["filed_date"],
            period_of_report=f["period_of_report"],
            accession_number=f["accession_number"],
            filing_url=f["filing_url"],
            raw_summary=summary,
        )
        db.add(filing_row)
        await db.commit()
        await db.refresh(filing_row)
        new_count += 1

        if summary:
            result = analyse_filing(summary)
            if result:
                db.add(FilingSentiment(
                    filing_id=filing_row.id,
                    ticker=ticker,
                    sentiment_score=result.sentiment_score,
                    quality_score=result.quality_score,
                    summary=result.summary,
                    key_risks=json.dumps(result.key_risks),
                    claude_model=result.claude_model,
                ))
                await db.commit()
                latest_sentiment = result.sentiment_score
                logger.info(
                    "%s sentiment: %.2f (quality %d) — %s",
                    ticker, result.sentiment_score, result.quality_score, result.summary[:80],
                )

    return new_count, latest_sentiment


async def run_job(db: AsyncSession) -> JobResult:
    errors: list[str] = []
    snapshots_written = 0
    new_filings = 0
    sentiments_run = 0
    alerts_fired = 0

    logger.info("Daily job starting — %d CEFs to process", len(CEF_UNIVERSE))

    # 1. Fetch all quotes (IO-bound but yfinance is sync; acceptable at this scale)
    try:
        quotes = fetch_all_quotes()
    except Exception as e:
        errors.append(f"Quote fetch failed: {e}")
        return JobResult(
            snapshots_written=0, new_filings_found=0,
            sentiments_run=0, alerts_fired=0, errors=errors,
        )

    for quote in quotes:
        ticker = quote.ticker
        try:
            # Step 1 — snapshot
            written = await _upsert_snapshot(quote, db)
            if written:
                snapshots_written += 1
                logger.info("Snapshot written: %s @ %.4f (disc %.2f%%)", ticker, quote.market_price or 0, quote.discount_pct or 0)

            # Step 1b — upsert distribution rate if we got one
            if quote.distribution_rate_pct is not None:
                await db.execute(
                    pg_insert(FundMetadata)
                    .values(ticker=ticker, distribution_rate_pct=quote.distribution_rate_pct)
                    .on_conflict_do_update(
                        index_elements=["ticker"],
                        set_={"distribution_rate_pct": quote.distribution_rate_pct, "updated_at": func.now()},
                    )
                )
                await db.commit()

            # Step 2 — quick Claude sentiment from CEFConnect holdings (no EDGAR needed)
            sentiment_score: float | None = None
            if quote.top_holdings:
                meta = CEF_UNIVERSE[ticker]
                holdings_text = "\n".join(quote.top_holdings)
                summary = (
                    f"Fund: {meta['name']} ({ticker})\n"
                    f"State focus: {meta['state']}\n"
                    f"Market price: ${quote.market_price:.4f}  NAV: ${quote.nav:.4f}  "
                    f"Discount/Premium: {quote.discount_pct:.2f}%\n\n"
                    f"Top holdings (name | fair value | % of fund):\n{holdings_text}"
                )
                result = analyse_filing(summary)
                if result:
                    sentiments_run += 1
                    sentiment_score = result.sentiment_score
                    logger.info("%s sentiment: %.2f (quality %d)", ticker, result.sentiment_score, result.quality_score)

            # Step 3 — EDGAR: detect new filings (deeper analysis, runs infrequently)
            n_new, edgar_sentiment = await _process_filings(ticker, db)
            new_filings += n_new
            if edgar_sentiment is not None:
                sentiment_score = edgar_sentiment  # EDGAR analysis overrides CEFConnect if available

            # Step 4 — signal
            alert = await evaluate_and_alert(quote, db, sentiment_score)
            if alert:
                alerts_fired += 1

        except Exception as e:
            msg = f"{ticker}: {e}"
            logger.error("Job error — %s", msg, exc_info=True)
            errors.append(msg)

    logger.info(
        "Daily job complete — snapshots=%d filings=%d sentiments=%d alerts=%d errors=%d",
        snapshots_written, new_filings, sentiments_run, alerts_fired, len(errors),
    )
    return JobResult(
        snapshots_written=snapshots_written,
        new_filings_found=new_filings,
        sentiments_run=sentiments_run,
        alerts_fired=alerts_fired,
        errors=errors,
    )

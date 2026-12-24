"""
CEF market data fetcher.

Source: CEFConnect fund pages (server-rendered, free).
The "Current" table row contains: Market Price | NAV | Premium/Discount%
We also extract top holdings for downstream Claude analysis.
"""

import json
import logging
import re
import time
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Fund universe is defined in cef_universe.json at the repo root.
# To add or remove a fund: edit that file and redeploy. No Python changes needed.
_UNIVERSE_FILE = Path(__file__).parent.parent.parent / "cef_universe.json"

def _load_universe() -> dict[str, dict]:
    entries = json.loads(_UNIVERSE_FILE.read_text())
    return {e["ticker"]: {k: v for k, v in e.items() if k != "ticker"} for e in entries}

CEF_UNIVERSE: dict[str, dict] = _load_universe()

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
    ),
}

# CEFConnect "Current" row: "Current $<price> $<nav> <prem/disc>%"
_CURRENT_ROW_RE = re.compile(
    r"Current\s+\$([\d.]+)\s+\$([\d.]+)\s+([-+]?[\d.]+)%", re.IGNORECASE
)
_DIST_RATE_RE = re.compile(r"Distribution Rate.*?([\d.]+)%", re.IGNORECASE)


class CEFQuote(NamedTuple):
    ticker: str
    state: str
    snapshot_date: date
    market_price: float | None
    nav: float | None
    discount_pct: float | None
    top_holdings: list[str]   # raw text rows for Claude context
    distribution_rate_pct: float | None


def _parse_cefconnect(html: str, ticker: str) -> tuple[float | None, float | None, float | None, list[str], float | None]:
    soup = BeautifulSoup(html, "lxml")

    market_price: float | None = None
    nav: float | None = None
    discount_pct: float | None = None
    holdings: list[str] = []

    for row in soup.find_all("tr"):
        text = row.get_text(" ", strip=True)

        # Price / NAV / premium row
        if market_price is None and text.startswith("Current"):
            m = _CURRENT_ROW_RE.match(text)
            if m:
                market_price = float(m.group(1))
                nav = float(m.group(2))
                # CEFConnect shows premium as positive; discount as negative.
                # Restate as (price-nav)/nav*100 to stay consistent.
                prem_disc = float(m.group(3))
                discount_pct = round((market_price - nav) / nav * 100, 4) if nav else prem_disc

        # Holdings rows contain a dollar amount and a percentage
        elif "$" in text and "%" in text and len(text) < 120:
            # Skip fund-level stats rows
            if any(kw in text for kw in ["Total", "Average", "Inception", "Leverage", "Volume", "Earnings", "Bond Price"]):
                continue
            holdings.append(text)

    if market_price is None:
        logger.warning("Could not parse price/NAV from CEFConnect for %s", ticker)

    # Parse distribution rate from full page text
    full_text = soup.get_text(" ", strip=True)
    dist_match = _DIST_RATE_RE.search(full_text)
    distribution_rate_pct: float | None = float(dist_match.group(1)) if dist_match else None

    return market_price, nav, discount_pct, holdings[:12], distribution_rate_pct


def fetch_quote(ticker: str) -> CEFQuote:
    meta = CEF_UNIVERSE[ticker]
    today = datetime.utcnow().date()
    url = f"https://www.cefconnect.com/fund/{ticker}"

    market_price = nav = discount_pct = distribution_rate_pct = None
    holdings: list[str] = []

    try:
        with httpx.Client(timeout=20, headers=_HEADERS, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
        market_price, nav, discount_pct, holdings, distribution_rate_pct = _parse_cefconnect(resp.text, ticker)
    except Exception as e:
        logger.error("CEFConnect fetch failed for %s: %s", ticker, e)

    logger.info(
        "%s (%s): price=%.4f  nav=%.4f  discount=%.2f%%  holdings=%d  dist_rate=%s",
        ticker, meta["state"],
        market_price or 0, nav or 0, discount_pct or 0, len(holdings),
        f"{distribution_rate_pct:.2f}%" if distribution_rate_pct is not None else "N/A",
    )
    return CEFQuote(
        ticker=ticker,
        state=meta["state"],
        snapshot_date=today,
        market_price=market_price,
        nav=nav,
        discount_pct=discount_pct,
        top_holdings=holdings,
        distribution_rate_pct=distribution_rate_pct,
    )


def fetch_all_quotes(delay: float = 1.5) -> list[CEFQuote]:
    """Fetch all CEFs with a small delay between requests to be polite."""
    quotes = []
    for i, ticker in enumerate(CEF_UNIVERSE):
        if i > 0:
            time.sleep(delay)
        quotes.append(fetch_quote(ticker))
    return quotes

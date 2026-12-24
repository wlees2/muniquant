"""
Push local CEF snapshot history to the production Railway instance.

Fetches data from CEFConnect locally (no IP blocking), then uploads
it to the production /api/v1/signals/snapshots/bulk endpoint.

Usage:
    python scripts/push_to_prod.py
    python scripts/push_to_prod.py --ticker NXJ   # single fund retry
"""

import argparse
import json
import logging
import re
import sys
from datetime import date
from pathlib import Path

import httpx
import yfinance as yf
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def _validate(ticker: str, price: float, nav: float, disc: float | None) -> bool:
    if not price or price <= 0:
        logger.warning("SKIP %s — invalid price: %s", ticker, price)
        return False
    if not nav or nav <= 0:
        logger.warning("SKIP %s — invalid nav: %s", ticker, nav)
        return False
    if disc is not None and not (-50 < disc < 50):
        logger.warning("SKIP %s — discount out of range: %.2f", ticker, disc)
        return False
    if disc is not None and abs((price - nav) / nav * 100 - disc) > 1.0:
        logger.warning("SKIP %s — price/NAV inconsistency: reported=%.2f computed=%.2f", ticker, disc, (price - nav) / nav * 100)
        return False
    return True

PROD_URL = "https://app.muni-quant.com"
_UNIVERSE_FILE = Path(__file__).parent.parent / "cef_universe.json"

def _load_universe() -> dict[str, dict]:
    entries = json.loads(_UNIVERSE_FILE.read_text())
    return {e["ticker"]: {k: v for k, v in e.items() if k != "ticker"} for e in entries}

CEF_UNIVERSE = _load_universe()

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://www.cefconnect.com/",
    "X-Requested-With": "XMLHttpRequest",
}

_DIST_RATE_RE = re.compile(r"Distribution Rate.*?([\d.]+)%", re.IGNORECASE)

_HTML_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
    ),
}


def fetch_history(ticker: str, period: str = "1Y") -> list[dict]:
    url = f"https://www.cefconnect.com/api/v3/pricinghistory/{ticker}/{period}"
    with httpx.Client(timeout=20, headers=_HEADERS) as client:
        resp = client.get(url)
        resp.raise_for_status()
        body = resp.json()

    data = body.get("Data")
    if not data:
        raise ValueError(f"No 'Data' in response: {body}")
    rows = data.get("PriceHistory")
    if rows is None:
        raise ValueError(f"No 'PriceHistory' in Data: {data}")

    results = []
    for row in rows:
        d = row.get("DataDateJs")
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
        price_f = float(price)
        nav_f = float(nav)
        disc_f = float(disc) if disc is not None else None
        if not _validate(ticker, price_f, nav_f, disc_f):
            continue
        results.append({
            "snapshot_date": snap_date.isoformat(),
            "market_price": price_f,
            "nav": nav_f,
            "discount_pct": disc_f,
        })
    return results


def fetch_volume_history(tickers: list[str]) -> dict[str, dict[str, int]]:
    """Fetch 1Y daily volume for all tickers at once. Returns {ticker: {date_str: volume}}."""
    print("Fetching volume history from yfinance...")
    df = yf.download(tickers, period="1y", auto_adjust=False, progress=False)
    if df.empty or "Volume" not in df:
        print("  yfinance returned no volume data")
        return {}
    vol = df["Volume"]
    result: dict[str, dict[str, int]] = {}
    # Multi-ticker download returns a DataFrame; single-ticker returns a Series
    if hasattr(vol, "columns"):
        for ticker in tickers:
            if ticker in vol.columns:
                result[ticker] = {
                    d.strftime("%Y-%m-%d"): int(v)
                    for d, v in vol[ticker].items()
                    if v == v and v > 0  # filter NaN
                }
    else:
        ticker = tickers[0]
        result[ticker] = {
            d.strftime("%Y-%m-%d"): int(v)
            for d, v in vol.items()
            if v == v and v > 0
        }
    return result


def fetch_distribution_rate(ticker: str) -> float | None:
    url = f"https://www.cefconnect.com/fund/{ticker}"
    try:
        with httpx.Client(timeout=20, headers=_HTML_HEADERS, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
        text = BeautifulSoup(resp.text, "lxml").get_text(" ", strip=True)
        m = _DIST_RATE_RE.search(text)
        if m:
            return float(m.group(1))
    except Exception as e:
        print(f"  dist rate fetch failed for {ticker}: {e}")
    return None


def fetch_dividend_history(tickers: list[str]) -> dict[str, list[dict]]:
    """Fetch full dividend history from yfinance. Returns {ticker: [{ex_date, amount}]}."""
    print("Fetching dividend history from yfinance...")
    result: dict[str, list[dict]] = {}
    for ticker in tickers:
        try:
            divs = yf.Ticker(ticker).dividends
            rows = [
                {"ex_date": dt.strftime("%Y-%m-%d"), "amount": float(v)}
                for dt, v in divs.items()
                if v > 0
            ]
            result[ticker] = rows
            print(f"  {ticker}: {len(rows)} distributions")
        except Exception as e:
            print(f"  {ticker}: FAILED — {e}")
            result[ticker] = []
    return result


def _infer_frequency(rows: list[dict]) -> str | None:
    """Infer distribution frequency from spacing between ex-dates."""
    if len(rows) < 2:
        return None
    from datetime import date as date_type
    dates = sorted(date_type.fromisoformat(r["ex_date"]) for r in rows)
    if len(dates) < 2:
        return None
    gaps = [(dates[i+1] - dates[i]).days for i in range(len(dates)-1)]
    avg_gap = sum(gaps) / len(gaps)
    if avg_gap <= 35:
        return "Monthly"
    elif avg_gap <= 100:
        return "Quarterly"
    elif avg_gap <= 200:
        return "Semi-Annual"
    return "Annual"


def push_dividend_history(client: httpx.Client, rows: list[dict]) -> int:
    resp = client.post(f"{PROD_URL}/api/v1/signals/distribution-history/bulk", json=rows)
    resp.raise_for_status()
    return resp.json()["inserted"]


def push_dist_metadata(client: httpx.Client, items: list[dict]) -> int:
    resp = client.post(f"{PROD_URL}/api/v1/signals/fund-metadata/sustainability", json=items)
    resp.raise_for_status()
    return resp.json()["updated"]


def push_distribution_rates(client: httpx.Client, rates: list[dict]) -> int:
    resp = client.post(f"{PROD_URL}/api/v1/signals/distribution-rates", json=rates)
    resp.raise_for_status()
    return resp.json()["updated"]


def delete_null_rows(client: httpx.Client) -> int:
    resp = client.delete(f"{PROD_URL}/api/v1/signals/snapshots/nulls")
    resp.raise_for_status()
    deleted = resp.json()["deleted"]
    if deleted:
        print(f"Cleaned up {deleted} null snapshot(s)")
    return deleted


def get_token(client: httpx.Client, username: str, password: str) -> None:
    resp = client.post(
        f"{PROD_URL}/api/v1/auth/login",
        data={"username": username, "password": password},
    )
    resp.raise_for_status()
    print(f"Login: {resp.status_code}")


def push_snapshots(client: httpx.Client, ticker: str, state: str, rows: list[dict]) -> tuple[int, int]:
    payload = [{"ticker": ticker, "state": state, **r} for r in rows]
    resp = client.post(f"{PROD_URL}/api/v1/signals/snapshots/bulk", json=payload)
    resp.raise_for_status()
    body = resp.json()
    return body["inserted"], body.get("skipped", 0)


def main(tickers: list[str], username: str, password: str, period: str = "1Y"):
    volume_history = fetch_volume_history(tickers)

    with httpx.Client(timeout=30, follow_redirects=True) as client:
        get_token(client, username, password)
        delete_null_rows(client)

        grand_total = 0
        for ticker in tickers:
            info = CEF_UNIVERSE[ticker]
            ticker_vols = volume_history.get(ticker, {})
            print(f"Fetching {ticker}...", end=" ", flush=True)
            try:
                rows = fetch_history(ticker, period=period)
                for row in rows:
                    row["volume"] = ticker_vols.get(row["snapshot_date"])
                print(f"{len(rows)} rows fetched...", end=" ", flush=True)
            except Exception as e:
                print(f"FAILED fetch: {e}")
                continue

            try:
                inserted, skipped = push_snapshots(client, ticker, info["state"], rows)
                print(f"{inserted} inserted" + (f", {skipped} skipped" if skipped else ""))
                grand_total += inserted
            except Exception as e:
                print(f"FAILED push: {e}")

        print(f"\nDone. Total inserted: {grand_total}")

        # Fetch and push distribution rates
        print("\nFetching distribution rates...")
        rates = []
        for ticker in tickers:
            rate = fetch_distribution_rate(ticker)
            print(f"  {ticker}: {rate}%")
            rates.append({"ticker": ticker, "distribution_rate_pct": rate})

        if rates:
            try:
                upserted = push_distribution_rates(client, rates)
                print(f"Distribution rates upserted: {upserted}")
            except Exception as e:
                print(f"Distribution rate push failed: {e}")

        # Fetch and push dividend history + metadata
        dividend_history = fetch_dividend_history(tickers)

        all_dist_rows = []
        dist_metadata = []
        for ticker in tickers:
            rows = dividend_history.get(ticker, [])
            if not rows:
                continue
            freq = _infer_frequency(rows)
            # Tag each row with ticker + inferred frequency
            for row in rows:
                all_dist_rows.append({"ticker": ticker, "frequency": freq, **row})
            # Latest distribution for metadata
            latest = max(rows, key=lambda r: r["ex_date"])
            dist_metadata.append({
                "ticker": ticker,
                "distribution_frequency": freq,
                "last_distribution_amount": latest["amount"],
            })

        if all_dist_rows:
            try:
                inserted = push_dividend_history(client, all_dist_rows)
                print(f"Distribution history inserted: {inserted}")
            except Exception as e:
                print(f"Distribution history push failed: {e}")

        if dist_metadata:
            try:
                updated = push_dist_metadata(client, dist_metadata)
                print(f"Distribution metadata updated: {updated}")
            except Exception as e:
                print(f"Distribution metadata push failed: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", help="Single ticker to push (default: all)")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", required=True)
    parser.add_argument(
        "--period", default="1Y", choices=["1Y", "3Y", "5Y"],
        help="CEFConnect history window. 3Y/5Y return ~weekly rows — used for the one-time long-history backfill (10Y returns nothing).",
    )
    args = parser.parse_args()

    tickers = [args.ticker.upper()] if args.ticker else list(CEF_UNIVERSE.keys())
    main(tickers, args.username, args.password, period=args.period)

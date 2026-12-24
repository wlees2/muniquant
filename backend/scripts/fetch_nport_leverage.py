"""
Fetch leverage ratio from SEC EDGAR N-PORT filings and push to production.

Runs monthly (1st of each month via GitHub Actions) or manually.

Usage:
    python scripts/fetch_nport_leverage.py --password <pw>
    python scripts/fetch_nport_leverage.py --ticker NAC --password <pw>   # single retry
"""

import argparse
import logging
import sys
import time
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.data.cef import CEF_UNIVERSE
from app.data.sec_edgar import get_nport_leverage

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

PROD_URL = "https://app.muni-quant.com"


def get_token(client: httpx.Client, username: str, password: str) -> None:
    resp = client.post(
        f"{PROD_URL}/api/v1/auth/login",
        data={"username": username, "password": password},
    )
    resp.raise_for_status()
    print(f"Login: {resp.status_code}")


def push_leverage_metadata(client: httpx.Client, items: list[dict]) -> int:
    resp = client.post(f"{PROD_URL}/api/v1/signals/fund-metadata/leverage", json=items)
    resp.raise_for_status()
    return resp.json()["updated"]


def main(tickers: list[str], username: str, password: str) -> None:
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        get_token(client, username, password)

        results = []
        print("\nFetching N-PORT leverage data from EDGAR...")
        for ticker in tickers:
            print(f"  {ticker}...", end=" ", flush=True)
            parsed = get_nport_leverage(ticker)
            if not parsed:
                print("SKIPPED (no data)")
                continue

            ratio = parsed["leverage_ratio"]
            as_of = parsed["as_of"]
            pct = (ratio - 1) * 100

            results.append({
                "ticker": ticker,
                "leverage_ratio": ratio,
                "leverage_as_of": as_of.isoformat() if isinstance(as_of, date) else as_of,
            })
            print(f"leverage={pct:.1f}% (ratio={ratio}), as_of={as_of}")
            time.sleep(0.2)

        if not results:
            print("\nNo results to push.")
            return

        print(f"\nPushing {len(results)} records to prod...")
        try:
            updated = push_leverage_metadata(client, results)
            print(f"Updated: {updated}")
        except Exception as e:
            print(f"Push failed: {e}")
            sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", help="Single ticker (default: all)")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", required=True)
    args = parser.parse_args()

    tickers = [args.ticker.upper()] if args.ticker else list(CEF_UNIVERSE.keys())
    main(tickers, args.username, args.password)

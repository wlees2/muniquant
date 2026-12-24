"""
Fetch UNII per share and coverage ratio from SEC EDGAR N-CSR filings
and push to the production /api/v1/signals/fund-metadata/unii endpoint.

Runs monthly (1st of each month via GitHub Actions) or manually.

Usage:
    python scripts/fetch_edgar_unii.py --password <pw>
    python scripts/fetch_edgar_unii.py --ticker NAC --password <pw>   # single retry
"""

import argparse
import json
import logging
import sys
import time
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.data.sec_edgar import CEF_UNIVERSE, fetch_ncsr_unii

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


def get_annual_dist(client: httpx.Client, ticker: str) -> float | None:
    """Fetch the annual_total for a ticker from the distribution-sustainability endpoint."""
    try:
        resp = client.get(f"{PROD_URL}/api/v1/signals/distribution-sustainability")
        resp.raise_for_status()
        for item in resp.json():
            if item["ticker"] == ticker:
                return item.get("annual_total")
    except Exception as e:
        print(f"  Warning: could not fetch annual dist for {ticker}: {e}")
    return None


def push_unii_metadata(client: httpx.Client, items: list[dict]) -> int:
    resp = client.post(f"{PROD_URL}/api/v1/signals/fund-metadata/unii", json=items)
    resp.raise_for_status()
    return resp.json()["updated"]


def main(tickers: list[str], username: str, password: str) -> None:
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        get_token(client, username, password)

        # Fetch annual_total for all funds once (used for coverage calculation)
        print("\nFetching annual distribution totals from prod...")
        annual_dists: dict[str, float | None] = {}
        try:
            resp = client.get(f"{PROD_URL}/api/v1/signals/distribution-sustainability")
            resp.raise_for_status()
            for item in resp.json():
                annual_dists[item["ticker"]] = item.get("annual_total")
        except Exception as e:
            print(f"  Warning: {e}")

        results = []
        print("\nFetching N-CSR data from EDGAR...")
        for ticker in tickers:
            print(f"  {ticker}...", end=" ", flush=True)
            parsed = fetch_ncsr_unii(ticker)
            if not parsed:
                print("SKIPPED (no data)")
                continue

            nii = parsed.get("nii_per_share")
            as_of = parsed.get("as_of")
            form_type = parsed.get("form_type", "N-CSRS")

            # Coverage ratio = annualized NII per share / annual distributions per share
            coverage = None
            annual_dist = annual_dists.get(ticker)
            if nii is not None and annual_dist and annual_dist > 0:
                # N-CSRS = semi-annual filing → multiply by 2 to annualize
                # N-CSR  = annual filing → value is already full-year
                annualized_nii = nii * 2 if form_type == "N-CSRS" else nii
                coverage = round(annualized_nii / annual_dist, 4)
                # Sanity: coverage > 5.0 suggests mis-parse; discard
                if coverage > 5.0 or coverage < -2.0:
                    print(f"(coverage={coverage:.2f} out of range, discarding)", end=" ")
                    coverage = None

            results.append({
                "ticker": ticker,
                "unii_per_share": round(nii, 6) if nii is not None else None,
                "coverage_ratio": coverage,
                "unii_as_of": as_of.isoformat() if isinstance(as_of, date) else as_of,
            })
            print(
                f"NII/sh={'$'+str(round(nii,4)) if nii is not None else 'None'}, "
                f"coverage={str(round(coverage,3)) if coverage is not None else 'None'}, "
                f"as_of={as_of}"
            )
            time.sleep(0.2)

        if not results:
            print("\nNo results to push.")
            return

        print(f"\nPushing {len(results)} records to prod...")
        try:
            updated = push_unii_metadata(client, results)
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

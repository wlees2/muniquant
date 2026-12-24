"""MuniQuant MCP server — read-only access to app.muni-quant.com signals.

Wraps the production REST API (not the database — the API is the contract).
Runs locally over stdio; launched by Claude Desktop / Claude Code.

Env:
  MUNIQUANT_USERNAME   login for app.muni-quant.com (required)
  MUNIQUANT_PASSWORD   password (required)
  MUNIQUANT_BASE_URL   override for local dev (default https://app.muni-quant.com)

Setup: see the "AI / MCP access" section of the repo README.
"""

import json
import os

import httpx
from mcp.server import MCPServer  # mcp>=2.0 (renamed from FastMCP in 1.x)

BASE = os.environ.get("MUNIQUANT_BASE_URL", "https://app.muni-quant.com")

mcp = MCPServer("muniquant")

# Cloudflare 403s default Python user agents — a custom UA is mandatory
# (same lesson as tools/build_obsidian_vault.py).
_client = httpx.Client(
    base_url=BASE,
    timeout=30,
    headers={"User-Agent": "muniquant-mcp/1.0"},
)


def _login() -> None:
    resp = _client.post(
        "/api/v1/auth/login",
        data={
            "username": os.environ["MUNIQUANT_USERNAME"],
            "password": os.environ["MUNIQUANT_PASSWORD"],
        },
    )
    resp.raise_for_status()  # sets the ff_token cookie on the shared client


def _get(path: str, params: dict | None = None):
    """GET with lazy login and one re-login retry (the JWT expires after 7 days)."""
    if "ff_token" not in _client.cookies:
        _login()
    resp = _client.get(path, params=params or {})
    if resp.status_code == 401:
        _login()
        resp = _client.get(path, params=params or {})
    resp.raise_for_status()
    return resp.json()


def _trim_history(rows: list[dict]) -> list[dict]:
    for row in rows:
        if isinstance(row.get("recent_history"), list):
            row["recent_history"] = row["recent_history"][:4]
    return rows


def _filter_ticker(rows: list[dict], ticker: str) -> list[dict]:
    if not ticker:
        return rows
    t = ticker.upper()
    return [r for r in rows if r.get("ticker") == t]


@mcp.tool()
def get_fund_overview() -> str:
    """Current state of all 15 tracked municipal closed-end funds — the main board.

    Per fund: market price, NAV, premium/discount % (negative = discount),
    52-week z-score (stats.zscore; <= -1.5 = historically cheap vs its own
    history, >= +1.5 = historically rich), 3-year z-score (zscore_3y — a fund
    cheap on BOTH windows is cheap vs its long-run norm, not just a 1-year
    anomaly), fair-value residual model output (residual_pp = actual minus
    fitted discount in percentage points, negative = trading cheaper than
    fundamentals justify; residual_rank where 1 = cheapest vs fair value;
    residual_regressors = model inputs used), peer_outlier (discount beyond
    +/-2 SD of today's peer cross-section — a DATA-QUALITY caveat suggesting a
    stale or thin print, not a buy signal), thin_liquidity (20-day avg dollar
    volume below $250k — closing prints may be noise), and unacked_alerts.

    Call this FIRST for any "what looks cheap / rich / mispriced" question;
    the other tools add per-fund detail.
    """
    return json.dumps(_get("/api/v1/signals/overview"), default=str)


@mcp.tool()
def get_fund_detail(ticker: str) -> str:
    """Deep dive on one fund (ticker e.g. 'NAC'): overview row + distribution
    sustainability + multi-period returns + up to 10 most recent alerts.

    Sustainability fields: coverage_ratio < 1.0 means net investment income
    does not cover the payout (cut risk); leverage_ratio converts to effective
    leverage as (1 - 1/ratio) * 100, above 40% is high; trend is raised /
    stable / cut. Returns fields: 1W/1M/3M/1Y price return vs NAV return —
    divergence means the move is sentiment (discount change), not fundamentals.

    Use after get_fund_overview to explain WHY a fund is flagged.
    """
    t = ticker.upper()
    detail = {
        "overview": _filter_ticker(_get("/api/v1/signals/overview"), t),
        "sustainability": _trim_history(
            _filter_ticker(_get("/api/v1/signals/distribution-sustainability"), t)
        ),
        "returns": _filter_ticker(_get("/api/v1/signals/returns"), t),
        "recent_alerts": _get("/api/v1/signals/alerts", {"ticker": t, "limit": 10}),
    }
    return json.dumps(detail, default=str)


@mcp.tool()
def get_alerts(unacknowledged_only: bool = False, ticker: str = "", limit: int = 25) -> str:
    """Dislocation alerts, newest first, optionally filtered by ticker.

    Alerts fire when the 52-week discount z-score breaches +/-1.5 on two
    consecutive snapshots. severity tiers: 'watch' (dislocation only),
    'actionable' (2+ independent confirmations from fair value / flow /
    long-window z / coverage), 'high_conviction' (|z| >= 2 with multiple
    confirmations, no cautions). The context field carries the full metric
    board at trigger time (z-scores, residual, coverage, leverage, flow).
    description reads like a trade note. Older alerts may have null severity.
    """
    params: dict = {"unacknowledged_only": unacknowledged_only, "limit": min(limit, 200)}
    if ticker:
        params["ticker"] = ticker.upper()
    return json.dumps(_get("/api/v1/signals/alerts", params), default=str)


@mcp.tool()
def get_discount_history(ticker: str, since: str = "", limit: int = 120) -> str:
    """Daily price / NAV / premium-discount snapshots for one fund.

    since = 'YYYY-MM-DD' (optional). Use for trend and trajectory questions
    like "has NAC's discount been widening?". History pre-mid-2025 is roughly
    weekly (backfilled); daily after. discount_pct negative = discount.
    """
    params: dict = {"ticker": ticker.upper(), "limit": min(limit, 500)}
    if since:
        params["since"] = since
    return json.dumps(_get("/api/v1/signals/snapshots", params), default=str)


@mcp.tool()
def get_distribution_sustainability(ticker: str = "") -> str:
    """Distribution health for all funds (or one ticker): distribution rate %,
    frequency, trend (raised/stable/cut), annual total, NII per share,
    coverage_ratio (< 1.0 = payout not covered by income — cut risk, from SEC
    N-CSR filings), leverage_ratio (effective leverage = (1 - 1/ratio) * 100,
    > 40% is high, from SEC N-PORT filings), and recent payout history.
    """
    rows = _trim_history(_get("/api/v1/signals/distribution-sustainability"))
    return json.dumps(_filter_ticker(rows, ticker), default=str)


@mcp.tool()
def get_returns(ticker: str = "") -> str:
    """Multi-period returns for all funds (or one ticker): 1W/1M/3M/1Y price
    return, NAV return, and discount change, plus 52-week highs/lows for
    price, NAV, and discount. Price return diverging from NAV return means
    the move is sentiment (discount re-rating), not portfolio performance.
    """
    return json.dumps(_filter_ticker(_get("/api/v1/signals/returns"), ticker), default=str)


@mcp.tool()
def get_fund_flow(ticker: str = "") -> str:
    """Volume activity for all funds (or one ticker): latest daily volume,
    20-day average, volume_ratio, and spike flag (ratio >= 2.0 — someone is
    moving size in a normally sleepy name; flow tends to lead price-vs-NAV
    moves). data_days shows how much volume history backs the average.
    """
    return json.dumps(_filter_ticker(_get("/api/v1/signals/fund-flow"), ticker), default=str)


@mcp.tool()
def get_tax_equivalent_yield() -> str:
    """Distribution rate and current discount per fund, for tax-equivalent
    yield math. TEY = distribution_rate_pct / (1 - federal_rate - state_rate)
    for an in-state holder; these are single-state muni funds, so both
    exemptions usually apply. The website computes TEY at selectable brackets;
    this returns the raw inputs.
    """
    return json.dumps(_get("/api/v1/signals/tey"), default=str)


if __name__ == "__main__":
    mcp.run()  # stdio transport (default)

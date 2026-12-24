"""Tool layer for the AI chat endpoint.

Mirrors the MCP server's tool set (mcp/server.py) but executes in-process:
the signals endpoint functions are called directly with an explicit
AsyncSession instead of over HTTP. All tools are strictly read-only.

FOOTGUN: list_snapshots / list_alerts declare Query(...) defaults. When
called as plain functions, an omitted parameter receives the Query object
itself (which breaks .limit()), so the executor passes EVERY parameter
explicitly on those calls.
"""

import json
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.signals import (
    distribution_sustainability,
    fund_flow,
    fund_overview,
    fund_returns,
    list_alerts,
    list_snapshots,
    tax_equivalent_yield,
)
from app.data.cef import CEF_UNIVERSE

_TICKERS = sorted(CEF_UNIVERSE.keys())

# Human-readable breadcrumbs streamed to the chat UI while a tool runs
TOOL_LABELS = {
    "get_fund_overview": "Checking the fund board…",
    "get_fund_detail": "Pulling fund detail…",
    "get_alerts": "Reading the alert log…",
    "get_discount_history": "Loading discount history…",
    "get_distribution_sustainability": "Checking distribution health…",
    "get_returns": "Loading returns…",
    "get_fund_flow": "Checking volume flow…",
    "get_tax_equivalent_yield": "Loading TEY inputs…",
}

_TICKER_PROP = {
    "type": "string",
    "description": f"Fund ticker. Valid tickers: {', '.join(_TICKERS)}.",
}
_OPTIONAL_TICKER_PROP = {
    "type": "string",
    "description": f"Optional ticker filter ({', '.join(_TICKERS)}). Omit for all funds.",
}

# Module-level literal in fixed order — byte-stable across requests so the
# prompt cache prefix (tools render before system) never invalidates.
TOOLS = [
    {
        "name": "get_fund_overview",
        "description": (
            "Current state of all 15 tracked municipal closed-end funds — the main "
            "board. Per fund: market price, NAV, premium/discount % (negative = "
            "discount), 52-week z-score (stats.zscore; <= -1.5 historically cheap, "
            ">= +1.5 historically rich), 3-year z-score (zscore_3y), fair-value "
            "residual model output (residual_pp = actual minus fitted discount in "
            "percentage points, negative = cheaper than fundamentals justify; "
            "residual_rank 1 = cheapest), peer_outlier (data-quality caveat, NOT a "
            "signal), thin_liquidity, and unacked alert count. Call this FIRST for "
            "any 'what looks cheap / rich / mispriced' question."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_fund_detail",
        "description": (
            "Deep dive on ONE fund: overview row + distribution sustainability "
            "(coverage_ratio < 1.0 = payout not covered by income; leverage_ratio "
            "-> effective leverage = (1 - 1/ratio) * 100, > 40% is high; trend "
            "raised/stable/cut) + multi-period returns (price vs NAV divergence = "
            "sentiment move) + up to 10 recent alerts. Use after get_fund_overview "
            "to explain WHY a fund is flagged."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"ticker": _TICKER_PROP},
            "required": ["ticker"],
        },
    },
    {
        "name": "get_alerts",
        "description": (
            "Dislocation alerts, newest first. Alerts fire when the 52-week "
            "discount z-score breaches +/-1.5 on two consecutive snapshots. "
            "severity: 'watch' (dislocation only), 'actionable' (2+ independent "
            "confirmations), 'high_conviction' (|z| >= 2, multiple confirmations, "
            "no cautions); older alerts may have null severity. context carries "
            "the full metric board at trigger time."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "unacknowledged_only": {
                    "type": "boolean",
                    "description": "Only alerts not yet acknowledged. Default false.",
                },
                "ticker": _OPTIONAL_TICKER_PROP,
                "limit": {"type": "integer", "description": "Max alerts (default 25, max 100)."},
            },
        },
    },
    {
        "name": "get_discount_history",
        "description": (
            "Daily price/NAV/premium-discount snapshots for one fund, for trend "
            "questions like 'has NAC's discount been widening?'. History before "
            "mid-2025 is roughly weekly (backfilled); daily after."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": _TICKER_PROP,
                "since": {"type": "string", "description": "Start date YYYY-MM-DD (optional)."},
                "limit": {"type": "integer", "description": "Max snapshots (default 120, max 500)."},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "get_distribution_sustainability",
        "description": (
            "Distribution health for all funds or one ticker: distribution rate %, "
            "frequency, trend (raised/stable/cut), NII per share, coverage_ratio "
            "(< 1.0 = cut risk, from SEC N-CSR), leverage_ratio (effective leverage "
            "(1 - 1/ratio) * 100, > 40% high, from SEC N-PORT), recent payouts."
        ),
        "input_schema": {"type": "object", "properties": {"ticker": _OPTIONAL_TICKER_PROP}},
    },
    {
        "name": "get_returns",
        "description": (
            "1W/1M/3M/1Y price return, NAV return, distribution-inclusive total "
            "returns (price_total_return, nav_total_return), and discount change "
            "per fund, plus 52-week highs/lows. Price return diverging from NAV "
            "return means the move is sentiment (discount re-rating), not "
            "portfolio performance. Quote total return when discussing holder outcomes."
        ),
        "input_schema": {"type": "object", "properties": {"ticker": _OPTIONAL_TICKER_PROP}},
    },
    {
        "name": "get_fund_flow",
        "description": (
            "Secondary-market trading activity per fund (not net asset flows): "
            "latest daily volume, 20-day average, dollar turnover (volume x close), "
            "volume_ratio, spike flag (>= 2.0x = someone moving size; flow tends "
            "to lead price-vs-NAV moves)."
        ),
        "input_schema": {"type": "object", "properties": {"ticker": _OPTIONAL_TICKER_PROP}},
    },
    {
        "name": "get_tax_equivalent_yield",
        "description": (
            "Distribution rate and current discount per fund — the raw inputs for "
            "tax-equivalent yield: TEY = rate / (1 - federal - state) for an "
            "in-state holder (single-state funds, so both exemptions apply)."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
]


def _dump(items) -> str:
    if isinstance(items, list):
        payload = [i.model_dump(mode="json", exclude_none=True) for i in items]
    else:
        payload = items
    return json.dumps(payload, default=str)


def _trim_history(items: list) -> list:
    for item in items:
        if getattr(item, "recent_history", None) and len(item.recent_history) > 4:
            item.recent_history = item.recent_history[:4]
    return items


def _filter_ticker(items: list, ticker: str | None) -> list:
    if not ticker:
        return items
    t = ticker.upper()
    return [i for i in items if i.ticker == t]


class ToolContext:
    """Per-request tool state: one AsyncSession plus memoized endpoint results.

    The list endpoints are N+1 loops over 15 funds — memoization means each
    runs at most once per chat request even if multiple tools need it.
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self._cache: dict[str, list] = {}

    async def _memo(self, key: str, fn):
        if key not in self._cache:
            self._cache[key] = await fn(db=self.db)
        return self._cache[key]

    async def overview(self):
        return await self._memo("overview", fund_overview)

    async def sustainability(self):
        return await self._memo("sustainability", distribution_sustainability)

    async def returns(self):
        return await self._memo("returns", fund_returns)

    async def flow(self):
        return await self._memo("flow", fund_flow)

    async def tey(self):
        return await self._memo("tey", tax_equivalent_yield)


async def execute_tool(name: str, tool_input: dict, ctx: ToolContext) -> str:
    """Dispatch a tool call; returns a compact JSON string.

    Raises on unknown tool or execution failure — the chat loop catches and
    converts to an is_error tool_result.
    """
    ticker = (tool_input.get("ticker") or "").upper() or None

    if name == "get_fund_overview":
        return _dump(await ctx.overview())

    if name == "get_fund_detail":
        if ticker not in CEF_UNIVERSE:
            return json.dumps({"error": f"Unknown ticker {ticker!r}. Valid: {_TICKERS}"})
        # Query-default footgun: every param explicit on list_alerts
        alerts = await list_alerts(
            ticker=ticker, unacknowledged_only=False, limit=10, db=ctx.db
        )
        return json.dumps(
            {
                "overview": json.loads(_dump(_filter_ticker(await ctx.overview(), ticker))),
                "sustainability": json.loads(
                    _dump(_trim_history(_filter_ticker(await ctx.sustainability(), ticker)))
                ),
                "returns": json.loads(_dump(_filter_ticker(await ctx.returns(), ticker))),
                "recent_alerts": json.loads(_dump(alerts)),
            },
            default=str,
        )

    if name == "get_alerts":
        limit = min(int(tool_input.get("limit") or 25), 100)
        alerts = await list_alerts(
            ticker=ticker,
            unacknowledged_only=bool(tool_input.get("unacknowledged_only", False)),
            limit=limit,
            db=ctx.db,
        )
        return _dump(alerts)

    if name == "get_discount_history":
        if ticker not in CEF_UNIVERSE:
            return json.dumps({"error": f"Unknown ticker {ticker!r}. Valid: {_TICKERS}"})
        since = None
        if tool_input.get("since"):
            since = date.fromisoformat(tool_input["since"])
        limit = min(int(tool_input.get("limit") or 120), 500)
        snaps = await list_snapshots(ticker=ticker, since=since, limit=limit, db=ctx.db)
        return _dump(snaps)

    if name == "get_distribution_sustainability":
        return _dump(_trim_history(_filter_ticker(await ctx.sustainability(), ticker)))

    if name == "get_returns":
        return _dump(_filter_ticker(await ctx.returns(), ticker))

    if name == "get_fund_flow":
        return _dump(_filter_ticker(await ctx.flow(), ticker))

    if name == "get_tax_equivalent_yield":
        return _dump(await ctx.tey())

    raise ValueError(f"Unknown tool: {name}")

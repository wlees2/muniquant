import json
from datetime import date, datetime

from pydantic import BaseModel, field_validator


class FundStats(BaseModel):
    mean_52w: float
    std_52w: float
    min_52w: float
    max_52w: float
    zscore: float | None


class FundOverviewItem(BaseModel):
    ticker: str
    state: str
    name: str
    manager: str
    latest_date: date | None
    market_price: float | None
    nav: float | None
    discount_pct: float | None
    stats: FundStats | None
    unacked_alerts: int
    zscore_3y: float | None = None
    window_3y_years: float | None = None
    residual_pp: float | None = None
    residual_z: float | None = None
    fitted_discount: float | None = None
    residual_rank: int | None = None
    residual_asof: date | None = None
    # Regressors that survived null-handling in the last fit, e.g. "tey_spread,coverage,leverage,log_volratio"
    residual_regressors: str | None = None
    # This fund's mean-imputed inputs in that fit, e.g. "coverage"
    residual_imputed: str | None = None
    peer_zscore: float | None = None
    peer_outlier: bool = False
    avg_20d_volume: int | None = None
    avg_20d_dollar_volume: float | None = None
    thin_liquidity: bool = False


class CEFSnapshotOut(BaseModel):
    id: int
    ticker: str
    state: str
    snapshot_date: date
    market_price: float | None
    nav: float | None
    discount_pct: float | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertOut(BaseModel):
    id: int
    ticker: str
    state: str
    alert_type: str
    discount_pct: float | None
    discount_zscore: float | None
    sentiment_score: float | None
    description: str
    severity: str | None = None
    context: dict | None = None
    triggered_at: datetime
    acknowledged: bool

    model_config = {"from_attributes": True}

    @field_validator("context", mode="before")
    @classmethod
    def parse_context_json(cls, v):
        if isinstance(v, str):
            try:
                return json.loads(v)
            except ValueError:
                return None
        return v


class JobResult(BaseModel):
    snapshots_written: int
    new_filings_found: int
    sentiments_run: int
    alerts_fired: int
    errors: list[str]


class TEYItem(BaseModel):
    ticker: str
    name: str
    state: str
    manager: str
    distribution_rate_pct: float | None
    discount_pct: float | None
    latest_date: date | None


class DistHistoryOut(BaseModel):
    ticker: str
    ex_date: date
    amount: float | None
    frequency: str | None

    model_config = {"from_attributes": True}


class DistSustainabilityItem(BaseModel):
    ticker: str
    name: str
    state: str
    distribution_rate_pct: float | None
    distribution_frequency: str | None
    last_distribution_amount: float | None
    last_ex_date: date | None
    trend: str | None        # "stable", "raised", "cut"
    annual_total: float | None   # sum of distributions in last 12 months
    dist_count_12m: int          # number of distributions in last 12 months
    unii_per_share: float | None = None
    coverage_ratio: float | None = None
    unii_as_of: date | None = None
    leverage_ratio: float | None = None
    leverage_as_of: date | None = None
    recent_history: list[DistHistoryOut]


class PeriodReturns(BaseModel):
    price_return: float | None     # % — price change only
    nav_return: float | None       # % — NAV change only
    price_total_return: float | None = None  # % — price change + distributions paid in period
    nav_total_return: float | None = None    # % — NAV change + distributions paid in period
    discount_change: float | None  # percentage points


class ReturnsItem(BaseModel):
    ticker: str
    name: str
    state: str
    latest_date: date | None
    market_price: float | None
    nav: float | None
    discount_pct: float | None
    w1: PeriodReturns
    m1: PeriodReturns
    m3: PeriodReturns
    y1: PeriodReturns
    price_52w_high: float | None
    price_52w_low: float | None
    nav_52w_high: float | None
    nav_52w_low: float | None
    discount_52w_high: float | None
    discount_52w_low: float | None


class FundFlowItem(BaseModel):
    ticker: str
    name: str
    state: str
    latest_date: date | None
    latest_volume: int | None
    avg_20d_volume: int | None
    latest_dollar_volume: float | None = None   # volume × close, latest day
    avg_20d_dollar_volume: float | None = None  # mean of daily volume × close over prior 20 days
    volume_ratio: float | None   # latest / 20d avg; None if < 2 days of history
    spike: bool                  # True when ratio >= 2.0
    data_days: int               # number of trading days with volume data

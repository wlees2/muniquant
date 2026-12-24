from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class CEFSnapshot(Base):
    """Daily market price + NAV snapshot for a tracked closed-end fund."""

    __tablename__ = "cef_snapshots"
    __table_args__ = (UniqueConstraint("ticker", "snapshot_date", name="uq_cef_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    state: Mapped[str] = mapped_column(String(2), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    market_price: Mapped[float | None] = mapped_column(Float)
    nav: Mapped[float | None] = mapped_column(Float)
    # (market_price - nav) / nav * 100 — negative means discount
    discount_pct: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SECFiling(Base):
    """Metadata for an N-PORT or N-CSR filing pulled from SEC EDGAR for a CEF."""

    __tablename__ = "sec_filings"
    __table_args__ = (UniqueConstraint("accession_number", name="uq_accession"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    cik: Mapped[str] = mapped_column(String(10), nullable=False)
    form_type: Mapped[str] = mapped_column(String(20), nullable=False)
    filed_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_of_report: Mapped[date | None] = mapped_column(Date)
    accession_number: Mapped[str] = mapped_column(String(25), nullable=False)
    filing_url: Mapped[str | None] = mapped_column(String(512))
    # Extracted text summary passed to Claude for analysis
    raw_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class FilingSentiment(Base):
    """Claude-extracted fundamental quality assessment for a single SEC filing."""

    __tablename__ = "filing_sentiments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filing_id: Mapped[int] = mapped_column(Integer, ForeignKey("sec_filings.id"), nullable=False, index=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    # -1.0 (very negative) to +1.0 (very positive)
    sentiment_score: Mapped[float | None] = mapped_column(Float)
    # 0–100 composite portfolio quality score
    quality_score: Mapped[float | None] = mapped_column(Float)
    summary: Mapped[str | None] = mapped_column(Text)
    # JSON-encoded list of key risk strings
    key_risks: Mapped[str | None] = mapped_column(Text)
    claude_model: Mapped[str | None] = mapped_column(String(64))
    analyzed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Alert(Base):
    """
    Dislocation alert: fired when a CEF's discount Z-score exceeds threshold
    and/or filing sentiment diverges materially from market pricing.
    """

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    state: Mapped[str] = mapped_column(String(2), nullable=False)
    # "discount_wide", "discount_narrow", "fundamental_risk", "fundamental_positive"
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    discount_pct: Mapped[float | None] = mapped_column(Float)
    discount_zscore: Mapped[float | None] = mapped_column(Float)
    sentiment_score: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # "watch" | "actionable" | "high_conviction" — null on pre-composite alerts
    severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # JSON blob of the full metric board at trigger time (residual, flow, coverage...)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class FundMetadata(Base):
    """Per-fund metadata that changes infrequently — distribution rate, etc."""

    __tablename__ = "fund_metadata"

    ticker: Mapped[str] = mapped_column(String(10), primary_key=True)
    distribution_rate_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    distribution_frequency: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_distribution_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    unii_per_share: Mapped[float | None] = mapped_column(Float, nullable=True)
    coverage_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    unii_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    leverage_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    leverage_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class BenchmarkYield(Base):
    """Daily benchmark yield series from FRED (e.g. DGS10) for TEY-spread math."""

    __tablename__ = "benchmark_yields"
    __table_args__ = (UniqueConstraint("series_id", "obs_date", name="uq_bench_series_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    series_id: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    obs_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DiscountResidual(Base):
    """
    Fair-value residual per fund: actual discount minus what a pooled
    regression on fundamentals (TEY spread, coverage, leverage, flow) predicts.
    Negative residual = trading cheaper than fundamentals justify.
    """

    __tablename__ = "discount_residuals"
    __table_args__ = (UniqueConstraint("ticker", "snapshot_date", name="uq_resid_ticker_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    discount_pct: Mapped[float | None] = mapped_column(Float)
    fitted_discount: Mapped[float | None] = mapped_column(Float)
    residual_pp: Mapped[float | None] = mapped_column(Float)
    residual_z: Mapped[float | None] = mapped_column(Float)
    n_rows_fit: Mapped[int | None] = mapped_column(Integer)
    # Comma-joined regressors that survived null-handling, e.g. "tey_spread,coverage"
    regressors_used: Mapped[str | None] = mapped_column(String(120))
    # This fund's mean-imputed inputs, e.g. "coverage,leverage"
    imputed_fields: Mapped[str | None] = mapped_column(String(120))
    computed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DistributionHistory(Base):
    """Per-fund distribution event history sourced from yfinance."""

    __tablename__ = "distribution_history"
    __table_args__ = (UniqueConstraint("ticker", "ex_date", name="uq_dist_exdate"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    ex_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[float | None] = mapped_column(Float)
    frequency: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

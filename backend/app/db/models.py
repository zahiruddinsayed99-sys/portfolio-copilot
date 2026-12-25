"""SQLite ORM models for portfolio-copilot."""

from datetime import date, datetime, timezone
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Instrument(Base):
    """Tracked benchmarks, sector indices, global macro tickers, ETFs, and stocks."""

    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    isin: Mapped[str | None] = mapped_column(String(16), nullable=True)
    amc: Mapped[str | None] = mapped_column(String(64), nullable=True)
    benchmark_symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    ohlcv_bars: Mapped[list["MarketOHLCV"]] = relationship(
        back_populates="instrument",
        cascade="all, delete-orphan",
    )


class MarketOHLCV(Base):
    """End-of-day OHLCV bars with (instrument_id, trade_date) uniqueness."""

    __tablename__ = "market_ohlcv"
    __table_args__ = (
        UniqueConstraint("instrument_id", "trade_date", name="uq_market_ohlcv_instrument_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trade_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="yfinance")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    instrument: Mapped["Instrument"] = relationship(back_populates="ohlcv_bars")


class INavSnapshot(Base):
    """ETF iNAV snapshots and premium/staleness tracking."""

    __tablename__ = "inav_snapshots"
    __table_args__ = (
        UniqueConstraint("instrument_id", "as_of_ts", "source", name="uq_inav_instrument_ts_source"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    as_of_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    inav_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    premium_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="VALID")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PortfolioSettings(Base):
    """Persisted portfolio configuration snapshot."""

    __tablename__ = "portfolio_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    total_capital: Mapped[float] = mapped_column(Float, nullable=False, default=15000.0)
    max_risk_per_trade_pct: Mapped[float] = mapped_column(Float, nullable=False, default=1.25)
    max_active_stocks: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    min_order_value: Mapped[float] = mapped_column(Float, nullable=False, default=2500.0)
    min_etf_order_value: Mapped[float] = mapped_column(Float, nullable=False, default=1000.0)
    drift_band_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    inav_max_premium_pct: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    max_drawdown_hwm_pct: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    max_stock_allocation_pct: Mapped[float] = mapped_column(Float, nullable=False, default=30.0)
    max_sector_allocation_pct: Mapped[float] = mapped_column(Float, nullable=False, default=40.0)
    decision_lock_expiry_sessions: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PortfolioHWM(Base):
    """Daily portfolio High-Water Mark and Defensive Mode state."""

    __tablename__ = "portfolio_hwm"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    as_of_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    peak_value: Mapped[float] = mapped_column(Float, nullable=False)
    current_value: Mapped[float] = mapped_column(Float, nullable=False)
    drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    defensive_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class Position(Base):
    """Personal portfolio holdings."""

    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_price: Mapped[float] = mapped_column(Float, nullable=False)
    stop_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    realized_pnl: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class DecisionLock(Base):
    """Anti-impulse locked recommendation parameters."""

    __tablename__ = "decision_locks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    entry_low: Mapped[float] = mapped_column(Float, nullable=False)
    entry_high: Mapped[float] = mapped_column(Float, nullable=False)
    max_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    hard_sl: Mapped[float] = mapped_column(Float, nullable=False)
    max_risk_inr: Mapped[float] = mapped_column(Float, nullable=False)
    invalidation_condition: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ExecutionOrder(Base):
    """Manual execution journal and partial-fill tracking."""

    __tablename__ = "execution_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    decision_lock_id: Mapped[int | None] = mapped_column(
        ForeignKey("decision_locks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    ordered_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    filled_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    broker: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class SyncRun(Base):
    """Idempotent EOD sync job execution log."""

    __tablename__ = "sync_runs"
    __table_args__ = (
        UniqueConstraint("run_date", "job_name", name="uq_sync_run_date_job"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    job_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="STARTED")
    records_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReconciliationFlag(Base):
    """Broker CSV reconciliation mismatches against personal positions."""

    __tablename__ = "reconciliation_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    flag_type: Mapped[str] = mapped_column(String(32), nullable=False)
    expected_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    csv_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    broker: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

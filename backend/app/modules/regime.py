"""Market, sector, and ETF benchmark regime classification with 2-day hysteresis."""

from collections.abc import Sequence
from datetime import date
from typing import Literal
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Instrument, MarketOHLCV

RegimeMode = Literal["BULLISH", "NEUTRAL", "BEARISH"]
SwingStructure = Literal["HH_HL", "LH_LL", "RANGE"]

TRACKED_SECTOR_INDICES: tuple[str, ...] = (
    "^NSEBANK",
    "^CNXIT",
    "^CNXPHARMA",
    "^CNXAUTO",
    "^CNXFMCG",
    "^CNXMETAL",
    "^CNXREALTY",
)


class InstrumentRegimeResult(BaseModel):
    """Technical indicators and regime classification for one instrument."""

    symbol: str
    regime: RegimeMode
    close: float
    ema20: float
    ema50: float
    ema200: float | None
    rsi14: float | None
    atr14: float | None
    structure: SwingStructure


def compute_ema(values: Sequence[float], period: int) -> list[float]:
    """Compute Exponential Moving Average series."""
    if not values:
        raise ValueError("Cannot compute EMA on empty series.")
    if period <= 0:
        raise ValueError("EMA period must be positive.")

    multiplier = 2.0 / (period + 1)
    if len(values) < period:
        # Graceful fallback when history is shorter than period
        ema_vals = [float(values[0])]
        for price in values[1:]:
            ema_vals.append((float(price) - ema_vals[-1]) * multiplier + ema_vals[-1])
        return ema_vals

    seed = sum(float(x) for x in values[:period]) / period
    ema_vals = [seed] * period
    for price in values[period:]:
        ema_vals.append((float(price) - ema_vals[-1]) * multiplier + ema_vals[-1])
    return ema_vals


def compute_rsi(closes: Sequence[float], period: int = 14) -> float | None:
    """Compute Wilder's RSI(14); returns None if fewer than period + 1 closes."""
    if len(closes) < period + 1:
        return None

    deltas = [float(closes[i]) - float(closes[i - 1]) for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(deltas)):
        avg_gain = ((avg_gain * (period - 1)) + gains[i]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[i]) / period

    if avg_loss == 0.0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def compute_atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
) -> float | None:
    """Compute Wilder's ATR(14); returns None if fewer than period + 1 bars."""
    if len(closes) < period + 1 or len(highs) != len(closes) or len(lows) != len(closes):
        return None

    true_ranges: list[float] = []
    for i in range(1, len(closes)):
        h = float(highs[i])
        l = float(lows[i])
        prev_c = float(closes[i - 1])
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        true_ranges.append(tr)

    atr = sum(true_ranges[:period]) / period
    for tr in true_ranges[period:]:
        atr = ((atr * (period - 1)) + tr) / period
    return atr


def detect_swing_structure(
    highs: Sequence[float],
    lows: Sequence[float],
    lookback: int = 5,
) -> SwingStructure:
    """Classify swing structure as HH_HL, LH_LL, or RANGE over two consecutive windows."""
    if len(highs) < lookback * 2 or len(lows) < lookback * 2:
        return "RANGE"

    prior_high = max(float(x) for x in highs[-(lookback * 2) : -lookback])
    prior_low = min(float(x) for x in lows[-(lookback * 2) : -lookback])
    recent_high = max(float(x) for x in highs[-lookback:])
    recent_low = min(float(x) for x in lows[-lookback:])

    if recent_high > prior_high and recent_low > prior_low:
        return "HH_HL"
    if recent_high < prior_high and recent_low < prior_low:
        return "LH_LL"
    return "RANGE"


def classify_series_regime(
    symbol: str,
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    lookback: int = 5,
) -> InstrumentRegimeResult:
    """Compute indicators and classify BULLISH | NEUTRAL | BEARISH."""
    if not closes or len(highs) != len(closes) or len(lows) != len(closes):
        raise ValueError(f"Invalid OHLCV series for {symbol}.")

    close_latest = float(closes[-1])
    ema20 = compute_ema(closes, 20)[-1]
    ema50 = compute_ema(closes, 50)[-1]
    ema200 = compute_ema(closes, 200)[-1] if len(closes) >= 200 else None
    rsi14 = compute_rsi(closes, 14)
    atr14 = compute_atr(highs, lows, closes, 14)
    structure = detect_swing_structure(highs, lows, lookback=lookback)

    if close_latest > ema20 > ema50 and structure == "HH_HL":
        regime: RegimeMode = "BULLISH"
    elif close_latest < ema20 < ema50 and structure == "LH_LL":
        regime = "BEARISH"
    else:
        regime = "NEUTRAL"

    return InstrumentRegimeResult(
        symbol=symbol,
        regime=regime,
        close=round(close_latest, 4),
        ema20=round(ema20, 4),
        ema50=round(ema50, 4),
        ema200=round(ema200, 4) if ema200 is not None else None,
        rsi14=round(rsi14, 2) if rsi14 is not None else None,
        atr14=round(atr14, 4) if atr14 is not None else None,
        structure=structure,
    )


def apply_regime_hysteresis(
    previous_confirmed: RegimeMode,
    recent_raw_signals: Sequence[RegimeMode],
    required_consecutive: int = 2,
) -> RegimeMode:
    """Transition overall portfolio regime only after 2 consecutive identical EOD closes.

    Note: Protective stop-loss and risk exits bypass hysteresis and trigger immediately.
    """
    if required_consecutive <= 1:
        return recent_raw_signals[-1] if recent_raw_signals else previous_confirmed

    if len(recent_raw_signals) < required_consecutive:
        return previous_confirmed

    tail = recent_raw_signals[-required_consecutive:]
    candidate = tail[0]
    if all(sig == candidate for sig in tail) and candidate != previous_confirmed:
        return candidate
    return previous_confirmed


def is_stock_entry_allowed_by_sector(
    nifty_regime: RegimeMode,
    sector_regime: RegimeMode,
) -> tuple[bool, str | None]:
    """Block fresh stock BUY if its sector is BEARISH, even when NIFTY is BULLISH."""
    if sector_regime == "BEARISH":
        return (
            False,
            f"Stock BUY blocked: sector regime is BEARISH (even though NIFTY is {nifty_regime}).",
        )
    if nifty_regime == "BEARISH":
        return (
            False,
            "Stock BUY blocked: overall NIFTY regime is BEARISH.",
        )
    return True, None


def load_ohlcv_series_from_db(
    session: Session,
    symbol: str,
    limit: int = 250,
) -> tuple[list[date], list[float], list[float], list[float]]:
    """Load ascending (dates, highs, lows, closes) for symbol from MarketOHLCV."""
    inst = session.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if inst is None:
        return [], [], [], []

    rows = session.scalars(
        select(MarketOHLCV)
        .where(MarketOHLCV.instrument_id == inst.id)
        .order_by(MarketOHLCV.trade_date.desc())
        .limit(limit)
    ).all()
    rows_asc = list(reversed(rows))
    return (
        [r.trade_date for r in rows_asc],
        [r.high for r in rows_asc],
        [r.low for r in rows_asc],
        [r.close for r in rows_asc],
    )

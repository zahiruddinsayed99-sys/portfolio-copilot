"""Data quality, OHLCV sanity checks, missing-bar detection, and iNAV freshness gates."""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
import math


class DataQualityStatus(str, Enum):
    """Explicit data quality states so downstream engines can fail closed."""

    FRESH = "FRESH"
    STALE = "STALE"
    MISSING = "MISSING"
    INVALID = "INVALID"


@dataclass(frozen=True)
class DataQualityResult:
    """Outcome of a data quality or freshness evaluation."""

    status: DataQualityStatus
    reason: str
    age_hours: float | None = None


DOMESTIC_GOLD_ETFS: frozenset[str] = frozenset({"SENSEXIETF.NS", "GOLDIETF.NS"})
INTERNATIONAL_ETFS: frozenset[str] = frozenset({"MAFANG.NS", "HNGSNGBEES.NS"})

DOMESTIC_INAV_MAX_AGE_HOURS: float = 24.0
INTERNATIONAL_INAV_MAX_AGE_HOURS: float = 36.0


def validate_ohlcv_bar(
    *,
    open_price: float | None,
    high_price: float | None,
    low_price: float | None,
    close_price: float | None,
    volume: float | None,
    bar_date: date | None = None,
    expected_date: date | None = None,
    max_age_days: int = 3,
) -> DataQualityResult:
    """Validate OHLCV schema, price/volume sanity, and date freshness."""
    prices = (open_price, high_price, low_price, close_price)
    if any(p is None for p in prices) or volume is None:
        return DataQualityResult(DataQualityStatus.MISSING, "OHLCV bar has missing price or volume fields.")

    assert open_price is not None and high_price is not None and low_price is not None and close_price is not None
    assert volume is not None

    if any(math.isnan(v) or math.isinf(v) for v in (*prices, volume)):
        return DataQualityResult(DataQualityStatus.INVALID, "OHLCV bar contains NaN or Inf.")

    if any(p <= 0.0 for p in prices) or volume < 0.0:
        return DataQualityResult(DataQualityStatus.INVALID, "OHLCV prices must be > 0 and volume >= 0.")

    if high_price < max(open_price, close_price):
        return DataQualityResult(DataQualityStatus.INVALID, "High price is below max(open, close).")

    if low_price > min(open_price, close_price):
        return DataQualityResult(DataQualityStatus.INVALID, "Low price is above min(open, close).")

    if high_price < low_price:
        return DataQualityResult(DataQualityStatus.INVALID, "High price is below low price.")

    if bar_date is not None and expected_date is not None:
        age_days = (expected_date - bar_date).days
        if age_days > max_age_days:
            return DataQualityResult(
                DataQualityStatus.STALE,
                f"OHLCV bar date {bar_date} is {age_days} days behind expected {expected_date}.",
                age_hours=age_days * 24.0,
            )

    return DataQualityResult(DataQualityStatus.FRESH, "OHLCV bar passed all sanity and freshness checks.")


def detect_missing_bars(present_dates: set[date], expected_dates: set[date]) -> list[date]:
    """Return sorted expected trading dates that are missing from present_dates."""
    return sorted(expected_dates - present_dates)


def get_inav_max_age_hours(symbol: str) -> float:
    """Return max allowed iNAV age in hours based on ETF market geography."""
    if symbol.upper() in INTERNATIONAL_ETFS:
        return INTERNATIONAL_INAV_MAX_AGE_HOURS
    return DOMESTIC_INAV_MAX_AGE_HOURS


def evaluate_inav_freshness(
    *,
    symbol: str,
    as_of_ts: datetime | None,
    now_utc: datetime | None = None,
) -> DataQualityResult:
    """Check whether an ETF iNAV timestamp is FRESH, STALE, or MISSING."""
    if as_of_ts is None:
        return DataQualityResult(DataQualityStatus.MISSING, f"{symbol}: iNAV timestamp is missing.")

    ref_now = now_utc or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)

    ts_utc = as_of_ts if as_of_ts.tzinfo is not None else as_of_ts.replace(tzinfo=timezone.utc)
    age_hours = max((ref_now - ts_utc).total_seconds() / 3600.0, 0.0)
    max_age = get_inav_max_age_hours(symbol)

    if age_hours > max_age:
        return DataQualityResult(
            DataQualityStatus.STALE,
            f"{symbol}: iNAV is stale ({age_hours:.1f}h old; max allowed {max_age:.1f}h).",
            age_hours=age_hours,
        )

    return DataQualityResult(
        DataQualityStatus.FRESH,
        f"{symbol}: iNAV is fresh ({age_hours:.1f}h old).",
        age_hours=age_hours,
    )

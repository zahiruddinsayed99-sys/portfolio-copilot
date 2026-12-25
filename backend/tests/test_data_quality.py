"""Unit tests for OHLCV sanity checks, missing-bar detection, and iNAV freshness gates."""

from datetime import date, datetime, timedelta, timezone

from backend.app.modules.data_quality import (
    DataQualityStatus,
    detect_missing_bars,
    evaluate_inav_freshness,
    validate_ohlcv_bar,
)


def test_ohlcv_valid_bar_is_fresh() -> None:
    res = validate_ohlcv_bar(
        open_price=100.0,
        high_price=105.0,
        low_price=98.0,
        close_price=103.0,
        volume=5000.0,
        bar_date=date(2026, 12, 24),
        expected_date=date(2026, 12, 24),
    )
    assert res.status == DataQualityStatus.FRESH


def test_ohlcv_sanity_checks_reject_invalid_bars() -> None:
    # High < close
    res_high = validate_ohlcv_bar(
        open_price=100.0,
        high_price=101.0,
        low_price=99.0,
        close_price=103.0,
        volume=1000.0,
    )
    assert res_high.status == DataQualityStatus.INVALID

    # Low > open
    res_low = validate_ohlcv_bar(
        open_price=100.0,
        high_price=105.0,
        low_price=101.0,
        close_price=103.0,
        volume=1000.0,
    )
    assert res_low.status == DataQualityStatus.INVALID

    # Negative volume
    res_vol = validate_ohlcv_bar(
        open_price=100.0,
        high_price=105.0,
        low_price=98.0,
        close_price=103.0,
        volume=-10.0,
    )
    assert res_vol.status == DataQualityStatus.INVALID

    # Missing field
    res_missing = validate_ohlcv_bar(
        open_price=100.0,
        high_price=105.0,
        low_price=98.0,
        close_price=None,
        volume=1000.0,
    )
    assert res_missing.status == DataQualityStatus.MISSING


def test_ohlcv_stale_and_missing_bars() -> None:
    stale_res = validate_ohlcv_bar(
        open_price=100.0,
        high_price=105.0,
        low_price=98.0,
        close_price=103.0,
        volume=1000.0,
        bar_date=date(2026, 12, 15),
        expected_date=date(2026, 12, 24),
        max_age_days=3,
    )
    assert stale_res.status == DataQualityStatus.STALE

    missing = detect_missing_bars(
        present_dates={date(2026, 12, 22), date(2026, 12, 24)},
        expected_dates={date(2026, 12, 22), date(2026, 12, 23), date(2026, 12, 24)},
    )
    assert missing == [date(2026, 12, 23)]


def test_inav_freshness_gates_domestic_vs_international() -> None:
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)

    # Domestic/Gold: 24h limit
    assert (
        evaluate_inav_freshness(
            symbol="SENSEXIETF.NS",
            as_of_ts=now - timedelta(hours=20),
            now_utc=now,
        ).status
        == DataQualityStatus.FRESH
    )
    assert (
        evaluate_inav_freshness(
            symbol="GOLDIETF.NS",
            as_of_ts=now - timedelta(hours=25),
            now_utc=now,
        ).status
        == DataQualityStatus.STALE
    )

    # International: 36h limit
    assert (
        evaluate_inav_freshness(
            symbol="MAFANG.NS",
            as_of_ts=now - timedelta(hours=30),
            now_utc=now,
        ).status
        == DataQualityStatus.FRESH
    )
    assert (
        evaluate_inav_freshness(
            symbol="HNGSNGBEES.NS",
            as_of_ts=now - timedelta(hours=37),
            now_utc=now,
        ).status
        == DataQualityStatus.STALE
    )

    # Missing timestamp
    assert (
        evaluate_inav_freshness(
            symbol="MAFANG.NS",
            as_of_ts=None,
            now_utc=now,
        ).status
        == DataQualityStatus.MISSING
    )

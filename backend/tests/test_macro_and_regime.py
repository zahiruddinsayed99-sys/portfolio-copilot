"""Tests for global macro bias, 2-day regime hysteresis, and Scenarios 1 & 2."""

from datetime import date, datetime, timedelta, timezone

from backend.app.modules.etf_intel import evaluate_etf_intel
from backend.app.modules.macro import evaluate_macro_from_series
from backend.app.modules.regime import (
    apply_regime_hysteresis,
    classify_series_regime,
    is_stock_entry_allowed_by_sector,
)


def _make_trend_series(
    start: float,
    step: float,
    count: int = 60,
    end_date: date = date(2026, 12, 24),
) -> tuple[list[date], list[float], list[float], list[float]]:
    dates = [end_date - timedelta(days=count - 1 - i) for i in range(count)]
    closes = [start + i * step for i in range(count)]
    highs = [c + 1.0 for c in closes]
    lows = [c - 1.0 for c in closes]
    return dates, highs, lows, closes


def test_macro_degrades_to_unknown_on_missing_or_stale_data() -> None:
    d_end = date(2026, 12, 24)
    series = {
        "GC=F": _make_trend_series(2000.0, 2.0, end_date=d_end),
        "SI=F": _make_trend_series(25.0, 0.1, end_date=d_end),
        "DX-Y.NYB": _make_trend_series(100.0, 0.2, end_date=d_end - timedelta(days=10)),  # stale
        # INR=X missing
    }
    res = evaluate_macro_from_series(series, expected_date=d_end)
    assert res.macro_bias == "UNKNOWN"
    assert len(res.data_quality_warnings) == 2


def test_macro_risk_off_when_dxy_and_usdinr_spike() -> None:
    d_end = date(2026, 12, 24)
    series = {
        "GC=F": _make_trend_series(2000.0, 1.0, end_date=d_end),
        "SI=F": _make_trend_series(25.0, 0.05, end_date=d_end),
        "DX-Y.NYB": _make_trend_series(100.0, 0.2, end_date=d_end),
        "INR=X": _make_trend_series(82.0, 0.05, end_date=d_end),
    }
    res = evaluate_macro_from_series(series, expected_date=d_end)
    assert res.macro_bias == "RISK_OFF"
    assert not res.data_quality_warnings


def test_two_day_regime_hysteresis() -> None:
    # Single-day flip does not change confirmed NEUTRAL
    assert apply_regime_hysteresis("NEUTRAL", ["NEUTRAL", "BULLISH"], required_consecutive=2) == "NEUTRAL"
    # Two consecutive EOD closes confirm transition to BULLISH
    assert apply_regime_hysteresis("NEUTRAL", ["BULLISH", "BULLISH"], required_consecutive=2) == "BULLISH"


def test_scenario_1_bullish_nifty_bearish_sector_blocks_buy() -> None:
    _, n_h, n_l, n_c = _make_trend_series(22000.0, 40.0)
    _, s_h, s_l, s_c = _make_trend_series(18000.0, -30.0)

    nifty = classify_series_regime("^NSEI", n_h, n_l, n_c)
    sector = classify_series_regime("^CNXIT", s_h, s_l, s_c)

    assert nifty.regime == "BULLISH"
    assert sector.regime == "BEARISH"

    allowed, reason = is_stock_entry_allowed_by_sector(nifty.regime, sector.regime)
    assert allowed is False
    assert reason is not None and "BEARISH" in reason


def test_scenario_2_bearish_nifty_bullish_goldietf_eligible_independently() -> None:
    _, n_h, n_l, n_c = _make_trend_series(24000.0, -40.0)
    _, g_h, g_l, g_c = _make_trend_series(55.0, 0.2)

    nifty = classify_series_regime("^NSEI", n_h, n_l, n_c)
    gold = classify_series_regime("GOLDIETF.NS", g_h, g_l, g_c)

    assert nifty.regime == "BEARISH"
    assert gold.regime == "BULLISH"

    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    etf_decision = evaluate_etf_intel(
        symbol="GOLDIETF.NS",
        market_price=67.2,
        inav_value=66.8,
        inav_as_of_ts=now - timedelta(hours=3),
        trend_eligible=(gold.regime == "BULLISH"),
        now_utc=now,
    )
    assert etf_decision.buy_eligible is True
    assert etf_decision.recommended_action == "BUY_DIP"

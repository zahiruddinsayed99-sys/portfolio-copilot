"""Tests for ETF intelligence: iNAV premium gate, independent eligibility, and fail-closed buys."""

from datetime import datetime, timedelta, timezone

from backend.app.modules.data_quality import DataQualityStatus
from backend.app.modules.etf_intel import evaluate_etf_intel


def test_mafang_blocked_above_inav_premium_limit_scenario_3() -> None:
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    # Market price 103.5 vs iNAV 100.0 => +3.5% > 2.0%
    decision = evaluate_etf_intel(
        symbol="MAFANG.NS",
        market_price=103.5,
        inav_value=100.0,
        inav_as_of_ts=now - timedelta(hours=4),
        trend_eligible=True,
        inav_max_premium_pct=2.0,
        now_utc=now,
    )
    assert decision.inav_status == DataQualityStatus.FRESH
    assert decision.premium_pct == 3.5
    assert decision.buy_eligible is False
    assert decision.exit_check_allowed is True
    assert decision.recommended_action == "BLOCKED"
    assert decision.block_reason is not None and "premium" in decision.block_reason.lower()


def test_goldietf_eligible_independently_scenario_2() -> None:
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    # Market price 60.5 vs iNAV 60.0 => +0.8333% <= 2.0%
    decision = evaluate_etf_intel(
        symbol="GOLDIETF.NS",
        market_price=60.5,
        inav_value=60.0,
        inav_as_of_ts=now - timedelta(hours=2),
        trend_eligible=True,
        inav_max_premium_pct=2.0,
        now_utc=now,
    )
    assert decision.inav_status == DataQualityStatus.FRESH
    assert decision.buy_eligible is True
    assert decision.exit_check_allowed is True
    assert decision.recommended_action == "BUY_DIP"
    assert decision.block_reason is None


def test_stale_or_missing_inav_blocks_buys_but_allows_exits() -> None:
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)

    stale_decision = evaluate_etf_intel(
        symbol="SENSEXIETF.NS",
        market_price=800.0,
        inav_value=799.0,
        inav_as_of_ts=now - timedelta(hours=30),
        trend_eligible=True,
        now_utc=now,
    )
    assert stale_decision.inav_status == DataQualityStatus.STALE
    assert stale_decision.buy_eligible is False
    assert stale_decision.exit_check_allowed is True
    assert stale_decision.recommended_action == "BLOCKED"

    missing_decision = evaluate_etf_intel(
        symbol="HNGSNGBEES.NS",
        market_price=300.0,
        inav_value=None,
        inav_as_of_ts=None,
        trend_eligible=True,
        now_utc=now,
    )
    assert missing_decision.inav_status == DataQualityStatus.MISSING
    assert missing_decision.buy_eligible is False
    assert missing_decision.exit_check_allowed is True
    assert missing_decision.recommended_action == "BLOCKED"

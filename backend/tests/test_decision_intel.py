"""Tests for stock_intel.py and decision_intel.py (Scenarios 8 & 12)."""

from datetime import datetime, timedelta, timezone

from backend.app.config import Settings
from backend.app.modules.decision_intel import (
    compute_lock_expiry,
    rank_daily_decisions,
    validate_decision_lock_execution,
)
from backend.app.modules.stock_intel import (
    StockAction,
    StockSignal,
    Urgency,
    evaluate_stock_signal,
)


def test_scenario_8_expired_decision_lock_rejected() -> None:
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    expired = validate_decision_lock_execution(
        entry_low=495.0,
        entry_high=505.0,
        max_qty=7,
        expires_at=now - timedelta(hours=1),
        status="ACTIVE",
        requested_price=500.0,
        requested_qty=5,
        now=now,
    )
    assert expired.allowed is False
    assert "expired" in expired.reason_en.lower()

    # Out of entry range and qty > max_qty also blocked
    bad_price = validate_decision_lock_execution(
        entry_low=495.0,
        entry_high=505.0,
        max_qty=7,
        expires_at=now + timedelta(hours=12),
        status="ACTIVE",
        requested_price=520.0,
        requested_qty=5,
        now=now,
    )
    assert bad_price.allowed is False

    valid = validate_decision_lock_execution(
        entry_low=495.0,
        entry_high=505.0,
        max_qty=7,
        expires_at=compute_lock_expiry(now, expiry_sessions=2),
        status="ACTIVE",
        requested_price=500.0,
        requested_qty=5,
        now=now,
    )
    assert valid.allowed is True


def test_scenario_12_no_eligible_setup_returns_no_action() -> None:
    blocked_sig = StockSignal(
        symbol="INFY",
        action=StockAction.BUY_DIP,
        urgency=Urgency.NORMAL,
        suggested_qty=5,
        entry_low=1490.0,
        entry_high=1510.0,
        hard_sl=1440.0,
        max_risk_inr=250.0,
        reason_en="Blocked",
        reason_hi="Blocked",
        blocked=True,
        block_reason="SECTOR_BEARISH",
    )
    hold_sig = StockSignal(
        symbol="TCS",
        action=StockAction.HOLD,
        urgency=Urgency.INFO,
        suggested_qty=0,
        entry_low=0.0,
        entry_high=0.0,
        hard_sl=3800.0,
        max_risk_inr=0.0,
        reason_en="Hold",
        reason_hi="Hold",
    )

    summary = rank_daily_decisions([blocked_sig, hold_sig])
    assert summary.is_no_action is True
    assert summary.primary_action is None
    assert "No action required today" in summary.message_en


def test_stock_signal_integration_with_risk_and_regime() -> None:
    settings = Settings(_env_file=None)
    # Valid BUY_DIP near EMA20 with RSI turning up
    buy_sig = evaluate_stock_signal(
        symbol="TCS",
        close=500.0,
        ema_20=502.0,
        ema_50=490.0,
        rsi_14=46.0,
        rsi_prev=42.0,
        atr_14=10.0,
        market_regime="BULLISH",
        sector_regime="BULLISH",
        settings=settings,
        available_cash=10000.0,
        current_portfolio_value=15000.0,
        hwm_value=15000.0,
    )
    assert buy_sig.action == StockAction.BUY_DIP
    assert buy_sig.suggested_qty > 0
    assert buy_sig.blocked is False

    # Critical SL_EXIT overrides everything
    sl_sig = evaluate_stock_signal(
        symbol="INFY",
        close=1400.0,
        ema_20=1450.0,
        ema_50=1460.0,
        rsi_14=35.0,
        rsi_prev=40.0,
        atr_14=20.0,
        market_regime="BULLISH",
        sector_regime="BULLISH",
        settings=settings,
        available_cash=5000.0,
        current_portfolio_value=15000.0,
        hwm_value=15000.0,
        current_position_qty=4,
        avg_price=1500.0,
        hard_sl=1420.0,
    )
    assert sl_sig.action == StockAction.SL_EXIT
    assert sl_sig.urgency == Urgency.CRITICAL
    assert sl_sig.suggested_qty == 4

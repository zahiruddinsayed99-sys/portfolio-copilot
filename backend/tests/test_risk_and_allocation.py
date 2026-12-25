"""Tests for risk sizing caps, HWM drawdown guard, no averaging down, and drift bands."""

from backend.app.modules.allocation import evaluate_allocation
from backend.app.modules.risk import (
    calculate_position_size,
    check_add_position_allowed,
    evaluate_hwm_drawdown,
)


def test_position_sizing_respects_caps_and_minimum_order_value() -> None:
    # ₹15,000 capital, 1.25% risk = ₹187.50 risk budget
    # Entry ₹500, SL ₹475 => ₹25/share risk => risk_based_qty = 7 (₹3,500)
    # Stock cap 30% = ₹4,500 => 9 shares; Sector cap 40% = ₹6,000 => 12 shares; Cash ₹10,000 => 20 shares
    res = calculate_position_size(
        entry_price=500.0,
        stop_loss=475.0,
        available_cash=10000.0,
        asset_class="STOCK",
        total_capital=15000.0,
    )
    assert res.eligible is True
    assert res.final_qty == 7
    assert res.order_value_inr == 3500.0
    assert res.max_risk_inr == 175.0

    # Below ₹2,500 minimum stock order value should be blocked
    small = calculate_position_size(
        entry_price=500.0,
        stop_loss=450.0,  # ₹50/share risk => 3 shares = ₹1,500 < ₹2,500
        available_cash=10000.0,
        asset_class="STOCK",
        total_capital=15000.0,
    )
    assert small.eligible is False
    assert small.final_qty == 0
    assert small.block_reason is not None and "below minimum" in small.block_reason.lower()


def test_scenario_5_hwm_drawdown_triggers_defensive_mode() -> None:
    # Peak ₹15,000 -> Current ₹13,700 => 8.67% drawdown >= 8.0%
    hwm = evaluate_hwm_drawdown(peak_value=15000.0, current_value=13700.0, max_drawdown_hwm_pct=8.0)
    assert hwm.defensive_mode is True
    assert hwm.fresh_stock_buys_allowed is False
    assert hwm.protective_exits_allowed is True

    sizing = calculate_position_size(
        entry_price=500.0,
        stop_loss=475.0,
        available_cash=10000.0,
        asset_class="STOCK",
        defensive_mode=hwm.defensive_mode,
    )
    assert sizing.eligible is False
    assert sizing.block_reason is not None and "DEFENSIVE_MODE" in sizing.block_reason


def test_scenario_6_stock_at_allocation_ceiling_blocks_add() -> None:
    # Stock already at ₹4,500 / ₹15,000 = 30.0% cap
    decision = check_add_position_allowed(
        avg_price=400.0,
        market_price=450.0,
        current_stock_value=4500.0,
        total_capital=15000.0,
        max_stock_allocation_pct=30.0,
    )
    assert decision.allowed is False
    assert decision.block_reason is not None and "ceiling" in decision.block_reason.lower()


def test_scenario_7_adding_to_losing_position_blocked() -> None:
    # Market price ₹380 < avg cost ₹400 (averaging down must be blocked)
    decision = check_add_position_allowed(
        avg_price=400.0,
        market_price=380.0,
        current_stock_value=2000.0,
        total_capital=15000.0,
        max_stock_allocation_pct=30.0,
    )
    assert decision.allowed is False
    assert decision.block_reason is not None and "averaging down" in decision.block_reason.lower()


def test_allocation_splits_and_drift_band_anti_churn() -> None:
    # NEUTRAL target is 40% / 50% / 10%. Actual 43% / 47% / 10% is within ±5.0% drift band.
    plan = evaluate_allocation(
        confirmed_regime="NEUTRAL",
        defensive_mode=False,
        stock_value=6450.0,
        etf_value=7050.0,
        cash_value=1500.0,
        drift_band_pct=5.0,
    )
    assert plan.effective_mode == "NEUTRAL"
    assert plan.rebalance_needed is False
    assert plan.forced_deployment is False

    # DEFENSIVE_MODE forces 10% / 70% / 20% target; 43% stock is +33% drift > 5%
    defensive_plan = evaluate_allocation(
        confirmed_regime="BULLISH",
        defensive_mode=True,
        stock_value=6450.0,
        etf_value=7050.0,
        cash_value=1500.0,
        drift_band_pct=5.0,
    )
    assert defensive_plan.effective_mode == "DEFENSIVE_MODE"
    assert (defensive_plan.target_stock_pct, defensive_plan.target_etf_pct, defensive_plan.target_cash_pct) == (
        10.0,
        70.0,
        20.0,
    )
    assert defensive_plan.rebalance_needed is True

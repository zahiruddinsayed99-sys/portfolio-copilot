"""Risk engine: position sizing caps, HWM drawdown guard, and no-averaging-down guard."""

import math
from typing import Literal
from pydantic import BaseModel

from backend.app.config import get_settings


class PositionSizingResult(BaseModel):
    """Output of decoupled risk-based position sizing."""

    eligible: bool
    final_qty: int
    order_value_inr: float
    max_risk_inr: float
    risk_based_qty: int
    stock_cap_qty: int
    sector_cap_qty: int
    cash_qty: int
    block_reason: str | None = None


class HWMDrawdownStatus(BaseModel):
    """High-Water-Mark drawdown guard state."""

    peak_value: float
    current_value: float
    drawdown_pct: float
    defensive_mode: bool
    fresh_stock_buys_allowed: bool
    protective_exits_allowed: bool = True
    reason: str | None = None


class AddPositionDecision(BaseModel):
    """Guardrail result for adding to an existing holding."""

    allowed: bool
    block_reason: str | None = None


def calculate_position_size(
    *,
    entry_price: float,
    stop_loss: float,
    available_cash: float,
    asset_class: Literal["STOCK", "ETF"] = "STOCK",
    current_stock_value: float = 0.0,
    current_sector_value: float = 0.0,
    defensive_mode: bool = False,
    total_capital: float | None = None,
    max_risk_per_trade_pct: float | None = None,
    max_stock_allocation_pct: float | None = None,
    max_sector_allocation_pct: float | None = None,
    min_order_value: float | None = None,
    min_etf_order_value: float | None = None,
) -> PositionSizingResult:
    """Compute min(risk_based_qty, stock_cap_qty, sector_cap_qty, cash_qty)."""
    settings = get_settings()
    capital = total_capital if total_capital is not None else settings.total_capital
    risk_pct = max_risk_per_trade_pct if max_risk_per_trade_pct is not None else settings.max_risk_per_trade_pct
    stock_cap_pct = (
        max_stock_allocation_pct if max_stock_allocation_pct is not None else settings.max_stock_allocation_pct
    )
    sector_cap_pct = (
        max_sector_allocation_pct if max_sector_allocation_pct is not None else settings.max_sector_allocation_pct
    )
    min_order = (
        (min_etf_order_value if min_etf_order_value is not None else settings.min_etf_order_value)
        if asset_class == "ETF"
        else (min_order_value if min_order_value is not None else settings.min_order_value)
    )

    if defensive_mode and asset_class == "STOCK":
        return PositionSizingResult(
            eligible=False,
            final_qty=0,
            order_value_inr=0.0,
            max_risk_inr=0.0,
            risk_based_qty=0,
            stock_cap_qty=0,
            sector_cap_qty=0,
            cash_qty=0,
            block_reason="DEFENSIVE_MODE active: fresh stock buys are blocked.",
        )

    if entry_price <= 0 or stop_loss <= 0 or stop_loss >= entry_price:
        return PositionSizingResult(
            eligible=False,
            final_qty=0,
            order_value_inr=0.0,
            max_risk_inr=0.0,
            risk_based_qty=0,
            stock_cap_qty=0,
            sector_cap_qty=0,
            cash_qty=0,
            block_reason="Invalid entry_price or stop_loss (must satisfy 0 < stop_loss < entry_price).",
        )

    risk_budget_inr = capital * (risk_pct / 100.0)
    per_unit_risk = entry_price - stop_loss
    risk_based_qty = max(0, math.floor(risk_budget_inr / per_unit_risk))

    stock_headroom = max(0.0, capital * (stock_cap_pct / 100.0) - current_stock_value)
    stock_cap_qty = math.floor(stock_headroom / entry_price)

    sector_headroom = max(0.0, capital * (sector_cap_pct / 100.0) - current_sector_value)
    sector_cap_qty = math.floor(sector_headroom / entry_price)

    cash_qty = max(0, math.floor(available_cash / entry_price))
    final_qty = min(risk_based_qty, stock_cap_qty, sector_cap_qty, cash_qty)
    order_val = final_qty * entry_price

    if final_qty <= 0:
        if stock_cap_qty == 0:
            reason = f"Stock allocation ceiling ({stock_cap_pct:.1f}%) reached."
        elif sector_cap_qty == 0:
            reason = f"Sector allocation ceiling ({sector_cap_pct:.1f}%) reached."
        elif cash_qty == 0:
            reason = "Insufficient available cash."
        else:
            reason = "Risk budget too small for 1 unit at given stop-loss."
        return PositionSizingResult(
            eligible=False,
            final_qty=0,
            order_value_inr=0.0,
            max_risk_inr=0.0,
            risk_based_qty=risk_based_qty,
            stock_cap_qty=stock_cap_qty,
            sector_cap_qty=sector_cap_qty,
            cash_qty=cash_qty,
            block_reason=reason,
        )

    if order_val < min_order:
        return PositionSizingResult(
            eligible=False,
            final_qty=0,
            order_value_inr=round(order_val, 2),
            max_risk_inr=round(final_qty * per_unit_risk, 2),
            risk_based_qty=risk_based_qty,
            stock_cap_qty=stock_cap_qty,
            sector_cap_qty=sector_cap_qty,
            cash_qty=cash_qty,
            block_reason=f"Order value ₹{order_val:,.2f} is below minimum ₹{min_order:,.2f}.",
        )

    return PositionSizingResult(
        eligible=True,
        final_qty=final_qty,
        order_value_inr=round(order_val, 2),
        max_risk_inr=round(final_qty * per_unit_risk, 2),
        risk_based_qty=risk_based_qty,
        stock_cap_qty=stock_cap_qty,
        sector_cap_qty=sector_cap_qty,
        cash_qty=cash_qty,
        block_reason=None,
    )


def evaluate_hwm_drawdown(
    *,
    peak_value: float,
    current_value: float,
    max_drawdown_hwm_pct: float | None = None,
) -> HWMDrawdownStatus:
    """Evaluate portfolio drawdown from High-Water Mark; activates DEFENSIVE_MODE on breach."""
    threshold = (
        max_drawdown_hwm_pct
        if max_drawdown_hwm_pct is not None
        else get_settings().max_drawdown_hwm_pct
    )
    if peak_value <= 0:
        return HWMDrawdownStatus(
            peak_value=peak_value,
            current_value=current_value,
            drawdown_pct=0.0,
            defensive_mode=False,
            fresh_stock_buys_allowed=True,
            protective_exits_allowed=True,
        )

    drawdown_pct = max(0.0, ((peak_value - current_value) / peak_value) * 100.0)
    breached = drawdown_pct >= threshold

    return HWMDrawdownStatus(
        peak_value=round(peak_value, 2),
        current_value=round(current_value, 2),
        drawdown_pct=round(drawdown_pct, 2),
        defensive_mode=breached,
        fresh_stock_buys_allowed=not breached,
        protective_exits_allowed=True,
        reason=(
            f"Drawdown {drawdown_pct:.2f}% >= {threshold:.1f}% HWM limit: DEFENSIVE_MODE activated."
            if breached
            else None
        ),
    )


def check_add_position_allowed(
    *,
    avg_price: float,
    market_price: float,
    current_stock_value: float,
    total_capital: float | None = None,
    max_stock_allocation_pct: float | None = None,
) -> AddPositionDecision:
    """Block ADD on losing positions (no averaging down) or at allocation ceiling."""
    settings = get_settings()
    capital = total_capital if total_capital is not None else settings.total_capital
    stock_cap_pct = (
        max_stock_allocation_pct if max_stock_allocation_pct is not None else settings.max_stock_allocation_pct
    )

    if market_price < avg_price:
        return AddPositionDecision(
            allowed=False,
            block_reason=(
                f"ADD blocked (no averaging down): market price ₹{market_price:,.2f} "
                f"< avg cost ₹{avg_price:,.2f}."
            ),
        )

    current_weight_pct = (current_stock_value / capital) * 100.0 if capital > 0 else 100.0
    if current_weight_pct >= stock_cap_pct:
        return AddPositionDecision(
            allowed=False,
            block_reason=(
                f"ADD blocked: position weight {current_weight_pct:.1f}% "
                f"is at/above {stock_cap_pct:.1f}% allocation ceiling."
            ),
        )

    return AddPositionDecision(allowed=True, block_reason=None)

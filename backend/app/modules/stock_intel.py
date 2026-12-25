from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from backend.app.config import Settings
from backend.app.modules.regime import RegimeMode
from backend.app.modules.risk import (
    calculate_position_size,
    check_add_position_allowed,
    evaluate_hwm_drawdown,
)


class StockAction(str, Enum):
    SL_EXIT = "SL_EXIT"
    SELL_ON_RISE = "SELL_ON_RISE"
    BUY_DIP = "BUY_DIP"
    ADD = "ADD"
    HOLD = "HOLD"
    NO_ACTION = "NO_ACTION"


class Urgency(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    NORMAL = "NORMAL"
    INFO = "INFO"


@dataclass(frozen=True)
class StockSignal:
    symbol: str
    action: StockAction
    urgency: Urgency
    suggested_qty: int
    entry_low: float
    entry_high: float
    hard_sl: float
    max_risk_inr: float
    reason_en: str
    reason_hi: str
    blocked: bool = False
    block_reason: Optional[str] = None


def evaluate_stock_signal(
    *,
    symbol: str,
    close: float,
    ema_20: float,
    ema_50: float,
    rsi_14: float,
    rsi_prev: float,
    atr_14: float,
    market_regime: RegimeMode,
    sector_regime: RegimeMode,
    settings: Settings,
    available_cash: float,
    current_portfolio_value: float,
    hwm_value: float,
    current_position_qty: int = 0,
    avg_price: float = 0.0,
    hard_sl: Optional[float] = None,
    trailing_sl: Optional[float] = None,
    current_sector_value: float = 0.0,
    data_is_fresh: bool = True,
) -> StockSignal:
    """Smart Accumulation V1.0 rule evaluation for a single cash-equity stock."""
    if not data_is_fresh or close <= 0:
        return StockSignal(
            symbol=symbol,
            action=StockAction.NO_ACTION,
            urgency=Urgency.INFO,
            suggested_qty=0,
            entry_low=0.0,
            entry_high=0.0,
            hard_sl=0.0,
            max_risk_inr=0.0,
            reason_en="Data is missing or stale. Safe mode active.",
            reason_hi="Data missing ya stale hai. Safe mode active hai.",
            blocked=True,
            block_reason="STALE_OR_MISSING_DATA",
        )

    # 1. Protective Priority: SL_EXIT never waits for regime hysteresis or data gates
    effective_sl = max(hard_sl or 0.0, trailing_sl or 0.0)
    if current_position_qty > 0 and effective_sl > 0 and close <= effective_sl:
        return StockSignal(
            symbol=symbol,
            action=StockAction.SL_EXIT,
            urgency=Urgency.CRITICAL,
            suggested_qty=current_position_qty,
            entry_low=close,
            entry_high=close,
            hard_sl=effective_sl,
            max_risk_inr=0.0,
            reason_en=f"Close ({close:.2f}) breached stop-loss ({effective_sl:.2f}). Exit full quantity.",
            reason_hi=f"Close ({close:.2f}) stop-loss ({effective_sl:.2f}) ke neeche hai. Poori quantity exit karein.",
        )

    # 2. SELL_ON_RISE (Trim) for existing holdings
    if current_position_qty > 0:
        near_ema20_bounce = ema_20 > 0 and abs(close - ema_20) / ema_20 <= 0.02
        if (
            (market_regime == "BEARISH" or sector_regime == "BEARISH")
            and near_ema20_bounce
        ) or rsi_14 >= 72.0:
            trim_qty = max(1, current_position_qty // 2)
            return StockSignal(
                symbol=symbol,
                action=StockAction.SELL_ON_RISE,
                urgency=Urgency.HIGH,
                suggested_qty=trim_qty,
                entry_low=round(close * 0.995, 2),
                entry_high=round(close * 1.005, 2),
                hard_sl=effective_sl,
                max_risk_inr=0.0,
                reason_en=(
                    f"Momentum stretched (RSI {rsi_14:.1f}) or weak regime bounce near EMA20. "
                    f"Consider trimming {trim_qty} shares."
                ),
                reason_hi=(
                    f"Momentum stretched hai (RSI {rsi_14:.1f}) ya weak regime mein EMA20 ke paas bounce hai. "
                    f"{trim_qty} shares trim karein."
                ),
            )

    # Drawdown guard check before any fresh BUY or ADD
    dd = evaluate_hwm_drawdown(
        peak_value=hwm_value,
        current_value=current_portfolio_value,
        max_drawdown_hwm_pct=settings.max_drawdown_hwm_pct,
    )
    if dd.defensive_mode:
        if current_position_qty > 0:
            return StockSignal(
                symbol=symbol,
                action=StockAction.HOLD,
                urgency=Urgency.INFO,
                suggested_qty=0,
                entry_low=0.0,
                entry_high=0.0,
                hard_sl=effective_sl,
                max_risk_inr=0.0,
                reason_en="Defensive Mode active (HWM drawdown breached). Hold with SL; no fresh adds.",
                reason_hi="Defensive Mode active hai (drawdown limit breach). SL ke saath hold karein; add na karein.",
                blocked=True,
                block_reason="DEFENSIVE_MODE",
            )
        return StockSignal(
            symbol=symbol,
            action=StockAction.NO_ACTION,
            urgency=Urgency.INFO,
            suggested_qty=0,
            entry_low=0.0,
            entry_high=0.0,
            hard_sl=0.0,
            max_risk_inr=0.0,
            reason_en="Defensive Mode active due to portfolio drawdown. Fresh stock buys paused.",
            reason_hi="Portfolio drawdown ki wajah se Defensive Mode active hai. Naye stock buys paused hain.",
            blocked=True,
            block_reason="DEFENSIVE_MODE",
        )

    # 3. ADD (existing profitable holding only, sector bullish, within caps)
    if current_position_qty > 0:
        current_position_value = current_position_qty * close
        add_check = check_add_position_allowed(
            market_price=close,
            avg_price=avg_price,
            current_stock_value=current_position_value,
            total_capital=current_portfolio_value,
            max_stock_allocation_pct=settings.max_stock_allocation_pct,
        )
        if sector_regime == "BULLISH" and add_check.allowed:
            near_ema20 = ema_20 > 0 and abs(close - ema_20) / ema_20 <= 0.02
            if near_ema20 and rsi_14 >= 45.0:
                stop_price = round(max(avg_price, close - max(atr_14 * 1.5, close * 0.03)), 2)
                sizing = calculate_position_size(
                    entry_price=close,
                    stop_loss=stop_price,
                    total_capital=current_portfolio_value,
                    available_cash=available_cash,
                    asset_class="STOCK",
                    current_stock_value=current_position_value,
                    current_sector_value=current_sector_value,
                    max_risk_per_trade_pct=settings.max_risk_per_trade_pct,
                    max_stock_allocation_pct=settings.max_stock_allocation_pct,
                    max_sector_allocation_pct=settings.max_sector_allocation_pct,
                    min_order_value=settings.min_order_value,
                    min_etf_order_value=settings.min_etf_order_value,
                )
                if sizing.final_qty > 0:
                    return StockSignal(
                        symbol=symbol,
                        action=StockAction.ADD,
                        urgency=Urgency.NORMAL,
                        suggested_qty=sizing.final_qty,
                        entry_low=round(close * 0.99, 2),
                        entry_high=round(close * 1.01, 2),
                        hard_sl=stop_price,
                        max_risk_inr=round(sizing.final_qty * max(0.0, close - stop_price), 2),
                        reason_en="Profitable trend pullback near EMA20 in a bullish sector.",
                        reason_hi="Profitable position ka bullish sector mein EMA20 ke paas pullback.",
                    )
        return StockSignal(
            symbol=symbol,
            action=StockAction.HOLD,
            urgency=Urgency.INFO,
            suggested_qty=0,
            entry_low=0.0,
            entry_high=0.0,
            hard_sl=effective_sl,
            max_risk_inr=0.0,
            reason_en="Holding within normal limits. Keep stop-loss active.",
            reason_hi="Position normal limits ke andar hai. Stop-loss active rakhein.",
            blocked=not add_check.allowed,
            block_reason=None if add_check.allowed else add_check.block_reason,
        )

    # 4. BUY_DIP (fresh stock entry)
    if sector_regime == "BEARISH":
        return StockSignal(
            symbol=symbol,
            action=StockAction.NO_ACTION,
            urgency=Urgency.INFO,
            suggested_qty=0,
            entry_low=0.0,
            entry_high=0.0,
            hard_sl=0.0,
            max_risk_inr=0.0,
            reason_en="This stock's sector is currently bearish. Fresh buy blocked.",
            reason_hi="Is stock ka sector abhi bearish hai. Naya buy blocked hai.",
            blocked=True,
            block_reason="SECTOR_BEARISH",
        )

    near_ema20 = ema_20 > 0 and abs(close - ema_20) / ema_20 <= 0.02
    near_ema50 = ema_50 > 0 and abs(close - ema_50) / ema_50 <= 0.02
    rsi_turning_up = 40.0 <= rsi_14 <= 55.0 and rsi_14 >= rsi_prev

    if (near_ema20 or near_ema50) and rsi_turning_up:
        stop_price = round(close - max(atr_14 * 1.5, close * 0.04), 2)
        sizing = calculate_position_size(
            entry_price=close,
            stop_loss=stop_price,
            total_capital=current_portfolio_value,
            available_cash=available_cash,
            asset_class="STOCK",
            current_stock_value=0.0,
            current_sector_value=current_sector_value,
            max_risk_per_trade_pct=settings.max_risk_per_trade_pct,
            max_stock_allocation_pct=settings.max_stock_allocation_pct,
            max_sector_allocation_pct=settings.max_sector_allocation_pct,
            min_order_value=settings.min_order_value,
            min_etf_order_value=settings.min_etf_order_value,
        )
        if sizing.final_qty > 0:
            return StockSignal(
                symbol=symbol,
                action=StockAction.BUY_DIP,
                urgency=Urgency.NORMAL,
                suggested_qty=sizing.final_qty,
                entry_low=round(close * 0.99, 2),
                entry_high=round(close * 1.01, 2),
                hard_sl=stop_price,
                max_risk_inr=round(sizing.final_qty * max(0.0, close - stop_price), 2),
                reason_en=(
                    f"Pullback near moving average with RSI ({rsi_14:.1f}) turning up. "
                    f"Sector is {sector_regime}."
                ),
                reason_hi=(
                    f"Moving average ke paas pullback aur RSI ({rsi_14:.1f}) upar mud raha hai. "
                    f"Sector {sector_regime} hai."
                ),
            )

    return StockSignal(
        symbol=symbol,
        action=StockAction.NO_ACTION,
        urgency=Urgency.INFO,
        suggested_qty=0,
        entry_low=0.0,
        entry_high=0.0,
        hard_sl=0.0,
        max_risk_inr=0.0,
        reason_en="No qualified pullback setup today.",
        reason_hi="Aaj koi qualified pullback setup nahi hai.",
    )
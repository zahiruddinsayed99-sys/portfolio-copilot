from __future__ import annotations

from dataclasses import asdict
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from backend.app.modules.setup_validator import (
    ValidationRequest,
    build_trade_recap,
    evaluate_active_trade,
    validate_manual_setup,
)

router = APIRouter(prefix="/api/v1/simulator", tags=["simulator"])


class ValidateSetupPayload(BaseModel):
    strategy: str = "OPTIONS_INTRADAY"
    direction: str = "CE"
    htf_ema_aligned: bool = True
    vwap_ok: bool = True
    confirmation_candle_closed: bool = False
    is_extended: bool = False
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    swing_level: Optional[float] = None
    target_price: Optional[float] = None
    capital: float = 15000.0
    risk_per_trade_pct: float = 0.5
    max_sl_pct_of_entry: float = 20.0
    min_rr: float = 1.5
    daily_loss_hit: bool = False
    trades_taken_today: int = 0
    max_trades_per_day: int = 2


class ActiveTradePayload(BaseModel):
    entry_price: float
    initial_sl: float
    current_price: float
    target_price: Optional[float] = None
    near_session_close: bool = False
    structure_broken: bool = False


class TradeRecapPayload(BaseModel):
    entry_price: float
    initial_sl: float
    exit_price: float
    qty: int
    followed_plan: bool = True
    charges_inr: float = 0.0


@router.post("/validate")
def api_validate_setup(payload: ValidateSetupPayload):
    req = ValidationRequest(**payload.model_dump())
    return asdict(validate_manual_setup(req))


@router.post("/active-trade")
def api_active_trade_advice(payload: ActiveTradePayload):
    return asdict(
        evaluate_active_trade(
            entry_price=payload.entry_price,
            initial_sl=payload.initial_sl,
            current_price=payload.current_price,
            target_price=payload.target_price,
            near_session_close=payload.near_session_close,
            structure_broken=payload.structure_broken,
        )
    )


@router.post("/recap")
def api_trade_recap(payload: TradeRecapPayload):
    return asdict(
        build_trade_recap(
            entry_price=payload.entry_price,
            initial_sl=payload.initial_sl,
            exit_price=payload.exit_price,
            qty=payload.qty,
            followed_plan=payload.followed_plan,
            charges_inr=payload.charges_inr,
        )
    )
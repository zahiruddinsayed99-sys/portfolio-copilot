"""Global macro bias engine for GC=F, SI=F, DX-Y.NYB, and INR=X."""

from collections.abc import Sequence
from datetime import date
from typing import Literal
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.modules.data_quality import DataQualityStatus, validate_ohlcv_bar
from backend.app.modules.regime import (
    RegimeMode,
    classify_series_regime,
    load_ohlcv_series_from_db,
)

MacroBias = Literal["RISK_ON", "NEUTRAL", "RISK_OFF", "UNKNOWN"]
MACRO_SYMBOLS: tuple[str, ...] = ("GC=F", "SI=F", "DX-Y.NYB", "INR=X")


class MacroTickerState(BaseModel):
    """Regime and freshness state for a single global macro ticker."""

    symbol: str
    quality_status: DataQualityStatus
    regime: RegimeMode | None = None
    close: float | None = None
    ema20: float | None = None
    ema50: float | None = None


class MacroAssessment(BaseModel):
    """Aggregated global macro bias with plain-English/Hinglish context."""

    macro_bias: MacroBias
    ticker_states: dict[str, MacroTickerState]
    data_quality_warnings: list[str]
    note_en: str
    note_hinglish: str


def evaluate_macro_from_series(
    series_by_symbol: dict[str, tuple[Sequence[date], Sequence[float], Sequence[float], Sequence[float]]],
    expected_date: date | None = None,
    max_age_days: int = 3,
) -> MacroAssessment:
    """Evaluate global macro bias; degrades to UNKNOWN if any ticker is STALE or MISSING."""
    ticker_states: dict[str, MacroTickerState] = {}
    warnings: list[str] = []

    for sym in MACRO_SYMBOLS:
        data = series_by_symbol.get(sym)
        if not data or not data[0]:
            ticker_states[sym] = MacroTickerState(
                symbol=sym,
                quality_status=DataQualityStatus.MISSING,
            )
            warnings.append(f"{sym}: Missing EOD macro OHLCV data.")
            continue

        dates, highs, lows, closes = data
        latest_date = dates[-1]
        dq = validate_ohlcv_bar(
            open_price=closes[-1],
            high_price=highs[-1],
            low_price=lows[-1],
            close_price=closes[-1],
            volume=0.0,
            bar_date=latest_date,
            expected_date=expected_date,
            max_age_days=max_age_days,
        )
        if dq.status != DataQualityStatus.FRESH:
            ticker_states[sym] = MacroTickerState(
                symbol=sym,
                quality_status=dq.status,
            )
            warnings.append(f"{sym}: {dq.reason}")
            continue

        res = classify_series_regime(sym, highs, lows, closes)
        ticker_states[sym] = MacroTickerState(
            symbol=sym,
            quality_status=DataQualityStatus.FRESH,
            regime=res.regime,
            close=res.close,
            ema20=res.ema20,
            ema50=res.ema50,
        )

    if warnings:
        return MacroAssessment(
            macro_bias="UNKNOWN",
            ticker_states=ticker_states,
            data_quality_warnings=warnings,
            note_en="Macro data is incomplete or stale; macro bias degraded to UNKNOWN (caution).",
            note_hinglish="Macro data adhura ya purana hai; isliye macro bias UNKNOWN par rakha gaya hai.",
        )

    dxy = ticker_states["DX-Y.NYB"]
    usdinr = ticker_states["INR=X"]

    dxy_spiking = dxy.regime == "BULLISH"
    inr_spiking = usdinr.regime == "BULLISH"
    dxy_calm = dxy.regime == "BEARISH"

    if dxy_spiking and inr_spiking:
        bias: MacroBias = "RISK_OFF"
        note_en = "Rising DXY and spiking USD/INR indicate global RISK_OFF pressure; stay defensive."
        note_hi = "DXY aur USD/INR dono badh rahe hain — global RISK_OFF caution hai, defensive rahein."
    elif dxy_calm and not inr_spiking:
        bias = "RISK_ON"
        note_en = "DXY is calm/falling and USD/INR is contained — supportive RISK_ON macro backdrop."
        note_hi = "DXY shant/gir raha hai aur USD/INR control mein hai — macro mahol RISK_ON hai."
    else:
        bias = "NEUTRAL"
        note_en = "Global macro signals (DXY, USD/INR, Gold, Silver) are mixed — NEUTRAL stance."
        note_hi = "Global macro signals mixed hain — NEUTRAL stance rakhein."

    return MacroAssessment(
        macro_bias=bias,
        ticker_states=ticker_states,
        data_quality_warnings=[],
        note_en=note_en,
        note_hinglish=note_hi,
    )


def evaluate_macro_from_db(
    session: Session,
    expected_date: date | None = None,
    max_age_days: int = 3,
) -> MacroAssessment:
    """Load the 4 global macro tickers from SQLite and evaluate macro bias."""
    series_map = {
        sym: load_ohlcv_series_from_db(session, sym)
        for sym in MACRO_SYMBOLS
    }
    return evaluate_macro_from_series(
        series_map,
        expected_date=expected_date,
        max_age_days=max_age_days,
    )

"""ETF intelligence: Price-vs-iNAV premium guardrails and independent ETF eligibility."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel

from backend.app.config import get_settings
from backend.app.modules.data_quality import DataQualityStatus, evaluate_inav_freshness


class ETFIntelDecision(BaseModel):
    """Independent evaluation result for a single core ETF."""

    symbol: str
    market_price: float | None
    inav_value: float | None
    premium_pct: float | None
    inav_status: DataQualityStatus
    trend_eligible: bool
    buy_eligible: bool
    exit_check_allowed: bool = True
    recommended_action: Literal["BUY_DIP", "HOLD", "BLOCKED"]
    block_reason: str | None = None
    block_reason_hinglish: str | None = None


def compute_premium_pct(market_price: float | None, inav_value: float | None) -> float | None:
    """Compute ((market_price - inav_value) / inav_value) * 100."""
    if market_price is None or inav_value is None or market_price <= 0 or inav_value <= 0:
        return None
    return ((market_price - inav_value) / inav_value) * 100.0


def evaluate_etf_intel(
    *,
    symbol: str,
    market_price: float | None,
    inav_value: float | None,
    inav_as_of_ts: datetime | None,
    trend_eligible: bool,
    inav_max_premium_pct: float | None = None,
    now_utc: datetime | None = None,
) -> ETFIntelDecision:
    """Evaluate ETF buy eligibility independently of NIFTY regime.

    Fail-closed for buys (MISSING/STALE iNAV or premium > threshold blocks BUY_DIP).
    Fail-open for risk exits (exit_check_allowed is always True).
    """
    max_premium = (
        inav_max_premium_pct
        if inav_max_premium_pct is not None
        else get_settings().inav_max_premium_pct
    )

    if inav_value is None or inav_value <= 0:
        inav_status = DataQualityStatus.MISSING
    else:
        freshness = evaluate_inav_freshness(
            symbol=symbol,
            as_of_ts=inav_as_of_ts,
            now_utc=now_utc,
        )
        inav_status = freshness.status

    premium_pct = compute_premium_pct(market_price, inav_value)

    if inav_status in (DataQualityStatus.MISSING, DataQualityStatus.STALE, DataQualityStatus.INVALID):
        return ETFIntelDecision(
            symbol=symbol,
            market_price=market_price,
            inav_value=inav_value,
            premium_pct=round(premium_pct, 4) if premium_pct is not None else None,
            inav_status=inav_status,
            trend_eligible=trend_eligible,
            buy_eligible=False,
            exit_check_allowed=True,
            recommended_action="BLOCKED",
            block_reason=f"BUY_DIP blocked: {symbol} iNAV is {inav_status.value} (HOLD/EXIT checks remain active).",
            block_reason_hinglish=f"BUY_DIP band hai: {symbol} ka iNAV {inav_status.value} hai (HOLD/EXIT check chalu rahega).",
        )

    if premium_pct is None:
        return ETFIntelDecision(
            symbol=symbol,
            market_price=market_price,
            inav_value=inav_value,
            premium_pct=None,
            inav_status=DataQualityStatus.MISSING,
            trend_eligible=trend_eligible,
            buy_eligible=False,
            exit_check_allowed=True,
            recommended_action="BLOCKED",
            block_reason=f"BUY_DIP blocked: {symbol} market price unavailable for iNAV comparison.",
            block_reason_hinglish=f"BUY_DIP band hai: {symbol} ka market price available nahi hai.",
        )

    if premium_pct > max_premium:
        return ETFIntelDecision(
            symbol=symbol,
            market_price=market_price,
            inav_value=inav_value,
            premium_pct=round(premium_pct, 4),
            inav_status=inav_status,
            trend_eligible=trend_eligible,
            buy_eligible=False,
            exit_check_allowed=True,
            recommended_action="BLOCKED",
            block_reason=(
                f"BUY_DIP blocked: {symbol} trades at +{premium_pct:.2f}% premium to iNAV "
                f"(limit +{max_premium:.2f}%)."
            ),
            block_reason_hinglish=(
                f"BUY_DIP band hai: {symbol} iNAV se +{premium_pct:.2f}% mehenga hai "
                f"(limit +{max_premium:.2f}%)."
            ),
        )

    if not trend_eligible:
        return ETFIntelDecision(
            symbol=symbol,
            market_price=market_price,
            inav_value=inav_value,
            premium_pct=round(premium_pct, 4),
            inav_status=inav_status,
            trend_eligible=False,
            buy_eligible=False,
            exit_check_allowed=True,
            recommended_action="HOLD",
            block_reason=f"{symbol} iNAV is within limit (+{premium_pct:.2f}%), but ETF trend is not eligible.",
            block_reason_hinglish=f"{symbol} ka iNAV theek hai (+{premium_pct:.2f}%), par trend abhi eligible nahi hai.",
        )

    return ETFIntelDecision(
        symbol=symbol,
        market_price=market_price,
        inav_value=inav_value,
        premium_pct=round(premium_pct, 4),
        inav_status=inav_status,
        trend_eligible=True,
        buy_eligible=True,
        exit_check_allowed=True,
        recommended_action="BUY_DIP",
        block_reason=None,
        block_reason_hinglish=None,
    )

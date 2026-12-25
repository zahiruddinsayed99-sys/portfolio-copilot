from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Sequence

from backend.app.modules.stock_intel import StockAction, StockSignal, Urgency

URGENCY_RANK = {
    Urgency.CRITICAL: 0,
    Urgency.HIGH: 1,
    Urgency.NORMAL: 2,
    Urgency.INFO: 3,
}


@dataclass(frozen=True)
class RankedDecisionSummary:
    primary_action: Optional[StockSignal]
    secondary_actions: List[StockSignal]
    message_en: str
    message_hi: str
    is_no_action: bool


@dataclass(frozen=True)
class LockValidationResult:
    allowed: bool
    reason_en: str
    reason_hi: str


def rank_daily_decisions(signals: Sequence[StockSignal]) -> RankedDecisionSummary:
    """Rank signals by urgency and return 1 primary action + secondary queue, or NO ACTION."""
    actionable = [
        s
        for s in signals
        if not s.blocked and s.action in (
            StockAction.SL_EXIT,
            StockAction.SELL_ON_RISE,
            StockAction.ADD,
            StockAction.BUY_DIP,
        )
    ]

    if not actionable:
        return RankedDecisionSummary(
            primary_action=None,
            secondary_actions=[],
            message_en="No action required today. Existing holdings are within limits and no new setup is confirmed.",
            message_hi="Aaj koi action lene ki zaroorat nahi hai. Holdings limits mein hain aur koi naya setup confirm nahi hai.",
            is_no_action=True,
        )

    ordered = sorted(
        actionable,
        key=lambda s: (URGENCY_RANK.get(s.urgency, 99), -s.max_risk_inr, s.symbol),
    )
    primary = ordered[0]
    secondary = ordered[1:]
    return RankedDecisionSummary(
        primary_action=primary,
        secondary_actions=secondary,
        message_en=f"Primary action: {primary.action.value} on {primary.symbol}. {primary.reason_en}",
        message_hi=f"Primary action: {primary.symbol} par {primary.action.value}. {primary.reason_hi}",
        is_no_action=False,
    )


def compute_lock_expiry(
    created_at: Optional[datetime] = None,
    expiry_sessions: int = 2,
) -> datetime:
    """Simple session-aware expiry (skips Sat/Sun; default 2 trading sessions)."""
    base = created_at or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    remaining = max(1, expiry_sessions)
    current = base
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:  # Mon-Fri
            remaining -= 1
    return current


def validate_decision_lock_execution(
    *,
    entry_low: float,
    entry_high: float,
    max_qty: int,
    expires_at: datetime,
    status: str,
    requested_price: float,
    requested_qty: int,
    now: Optional[datetime] = None,
) -> LockValidationResult:
    """Enforce Decision Lock anti-impulse rules before logging an execution."""
    check_now = now or datetime.now(timezone.utc)
    if check_now.tzinfo is None:
        check_now = check_now.replace(tzinfo=timezone.utc)
    lock_expiry = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)

    if status.upper() != "ACTIVE":
        return LockValidationResult(
            allowed=False,
            reason_en=f"Decision lock is {status} and cannot be executed.",
            reason_hi=f"Decision lock {status} hai, execute nahi ho sakta.",
        )

    if check_now > lock_expiry:
        return LockValidationResult(
            allowed=False,
            reason_en="Decision lock has expired. Run a fresh EOD evaluation instead of chasing.",
            reason_hi="Decision lock expire ho chuka hai. Price chase mat karein; fresh EOD evaluation karein.",
        )

    if requested_qty <= 0 or requested_qty > max_qty:
        return LockValidationResult(
            allowed=False,
            reason_en=f"Requested quantity ({requested_qty}) exceeds locked max quantity ({max_qty}).",
            reason_hi=f"Requested quantity ({requested_qty}) locked max quantity ({max_qty}) se zyada hai.",
        )

    if requested_price < entry_low or requested_price > entry_high:
        return LockValidationResult(
            allowed=False,
            reason_en=(
                f"Price ({requested_price:.2f}) is outside approved entry range "
                f"({entry_low:.2f}–{entry_high:.2f})."
            ),
            reason_hi=(
                f"Price ({requested_price:.2f}) approved entry range "
                f"({entry_low:.2f}–{entry_high:.2f}) ke bahar hai."
            ),
        )

    return LockValidationResult(
        allowed=True,
        reason_en="Execution complies with Decision Lock rules.",
        reason_hi="Execution Decision Lock rules ke mutabik hai.",
    )
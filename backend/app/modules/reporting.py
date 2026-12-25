from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from backend.app.modules.decision_intel import RankedDecisionSummary
from backend.app.modules.discipline import WeeklyDisciplineReport


@dataclass(frozen=True)
class DailyDigest:
    market_regime: str
    portfolio_value: float
    available_cash: float
    defensive_mode: bool
    primary_action_type: str
    primary_symbol: Optional[str]
    summary_en: str
    summary_hi: str
    what_to_avoid: List[str]


def build_daily_digest(
    *,
    market_regime: str,
    portfolio_value: float,
    available_cash: float,
    defensive_mode: bool,
    decision: RankedDecisionSummary,
    blocked_reasons: Optional[List[str]] = None,
) -> DailyDigest:
    """Single-screen Home summary answering the 5 TEDI questions."""
    avoid = list(blocked_reasons or [])
    if defensive_mode and "Defensive Mode active: no fresh stock buys." not in avoid:
        avoid.append("Defensive Mode active: no fresh stock buys.")

    if decision.is_no_action or decision.primary_action is None:
        return DailyDigest(
            market_regime=market_regime,
            portfolio_value=round(portfolio_value, 2),
            available_cash=round(available_cash, 2),
            defensive_mode=defensive_mode,
            primary_action_type="NO_ACTION",
            primary_symbol=None,
            summary_en=decision.message_en,
            summary_hi=decision.message_hi,
            what_to_avoid=avoid,
        )

    pa = decision.primary_action
    return DailyDigest(
        market_regime=market_regime,
        portfolio_value=round(portfolio_value, 2),
        available_cash=round(available_cash, 2),
        defensive_mode=defensive_mode,
        primary_action_type=pa.action.value,
        primary_symbol=pa.symbol,
        summary_en=decision.message_en,
        summary_hi=decision.message_hi,
        what_to_avoid=avoid,
    )


def format_weekly_markdown(report: WeeklyDisciplineReport, extra: Optional[Dict[str, Any]] = None) -> str:
    """Concise Markdown report for the 45-min weekend review."""
    lines = [
        "# Weekly Portfolio Review",
        "",
        f"- **Events Logged:** {report.total_events}",
        f"- **Followed:** {report.followed_count} ({report.compliance_pct:.1f}%)",
        f"- **Deviations:** {report.deviation_count}",
        "",
        f"> {report.summary_en}",
        f"> {report.summary_hi}",
    ]
    if extra:
        lines.append("")
        lines.append("## Snapshot")
        for k, v in extra.items():
            lines.append(f"- **{k}:** {v}")
    return "\n".join(lines)
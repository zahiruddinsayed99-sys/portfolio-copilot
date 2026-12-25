from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence


@dataclass(frozen=True)
class ComplianceEvent:
    event_type: str  # FOLLOWED | CHASED_EXPIRED | OUTSIDE_ENTRY_RANGE | QTY_INCREASE | SL_CHANGED | SKIPPED_SL
    symbol: str
    note: str = ""


@dataclass(frozen=True)
class WeeklyDisciplineReport:
    total_events: int
    followed_count: int
    deviation_count: int
    compliance_pct: float
    breakdown: Dict[str, int]
    summary_en: str
    summary_hi: str


def build_weekly_discipline_report(events: Sequence[ComplianceEvent]) -> WeeklyDisciplineReport:
    """Produce a neutral, non-judgmental weekly compliance summary."""
    total = len(events)
    if total == 0:
        return WeeklyDisciplineReport(
            total_events=0,
            followed_count=0,
            deviation_count=0,
            compliance_pct=100.0,
            breakdown={},
            summary_en="No executions or recommendations logged this week.",
            summary_hi="Is hafte koi execution ya recommendation log nahi hua.",
        )

    followed = sum(1 for e in events if e.event_type == "FOLLOWED")
    deviations = total - followed
    breakdown: Dict[str, int] = {}
    for e in events:
        if e.event_type != "FOLLOWED":
            breakdown[e.event_type] = breakdown.get(e.event_type, 0) + 1

    pct = round((followed / total) * 100.0, 1)
    summary_en = (
        f"This week, you followed {followed} of {total} recommendations ({pct:.1f}%)."
    )
    summary_hi = (
        f"Is hafte aapne {total} mein se {followed} recommendations follow kiye ({pct:.1f}%)."
    )
    if deviations == 0:
        summary_en += " No rule deviations occurred."
        summary_hi += " Koi rule deviation nahi hua."
    else:
        parts = ", ".join(f"{k}: {v}" for k, v in sorted(breakdown.items()))
        summary_en += f" Deviations recorded — {parts}."
        summary_hi += f" Record hue deviations — {parts}."

    return WeeklyDisciplineReport(
        total_events=total,
        followed_count=followed,
        deviation_count=deviations,
        compliance_pct=pct,
        breakdown=breakdown,
        summary_en=summary_en,
        summary_hi=summary_hi,
    )
"""Stateless, read-only 3rd-party portfolio CSV audit engine.

Processes uploaded CSVs strictly in memory with zero writes to Position,
PortfolioHWM, DecisionLock, ExecutionOrder, or any personal portfolio table.
"""

import csv
from dataclasses import dataclass
import io
import math
from typing import Literal

from pydantic import BaseModel, Field

RecommendedAction = Literal[
    "HOLD",
    "TIGHTEN_SL",
    "SELL_ON_RISE",
    "EXIT",
    "REVIEW_MISSING_DATA",
]


@dataclass(frozen=True)
class MarketQuote:
    """Optional read-only market reference for an audited symbol."""

    market_price: float | None = None
    inav_value: float | None = None
    is_stale: bool = False
    trend_status: str = "UNKNOWN"
    is_known_instrument: bool = False
    asset_class: str | None = None
    sector: str | None = None


class ParsedHoldingRow(BaseModel):
    """Normalized in-memory representation of one CSV holding row."""

    symbol: str
    qty: float = Field(gt=0)
    avg_price: float = Field(gt=0)
    market_price: float | None = Field(default=None, gt=0)
    sector: str | None = None
    sl: float | None = Field(default=None, gt=0)
    broker: str | None = None
    asset_class: str | None = None


class HoldingAuditItem(BaseModel):
    """Per-holding audit row in the generated report."""

    symbol: str
    asset_class: str
    sector: str
    qty: float
    avg_cost: float
    market_price: float | None
    current_value: float
    pnl_inr: float
    pnl_pct: float
    weight_pct: float
    trend_sector_status: str
    risk_flag: str
    recommended_action: RecommendedAction
    reason: str
    reason_hinglish: str | None = None


class PriorityActionStep(BaseModel):
    """Concrete, ordered action step with exact qty and ₹ impact."""

    priority: int
    symbol: str
    action: RecommendedAction
    suggested_qty: int
    estimated_value_inr: float
    rationale: str


class ExecutiveSummary(BaseModel):
    """Top-level metrics for the audited 3rd-party portfolio."""

    total_value_inr: float
    total_cost_inr: float
    unrealized_pnl_inr: float
    unrealized_pnl_pct: float
    stock_pct: float
    etf_pct: float
    cash_pct: float
    concentration_flags: list[str]
    overall_risk_status: Literal["HEALTHY", "CAUTION", "HIGH_RISK"]


class PortfolioAuditReport(BaseModel):
    """Complete stateless audit output for a 3rd-party CSV portfolio."""

    executive_summary: ExecutiveSummary
    holdings: list[HoldingAuditItem]
    priority_action_plan: list[PriorityActionStep]
    data_metadata_gaps: list[str]
    thresholds_used: dict[str, float]
    markdown_report: str | None = None


_HEADER_ALIASES: dict[str, str] = {
    "symbol": "symbol",
    "tradingsymbol": "symbol",
    "trading_symbol": "symbol",
    "instrument": "symbol",
    "ticker": "symbol",
    "qty": "qty",
    "quantity": "qty",
    "net_qty": "qty",
    "avg_price": "avg_price",
    "avg_cost": "avg_price",
    "average_price": "avg_price",
    "buy_avg": "avg_price",
    "market_price": "market_price",
    "ltp": "market_price",
    "last_price": "market_price",
    "current_price": "market_price",
    "cmp": "market_price",
    "sector": "sector",
    "sl": "sl",
    "stop_loss": "sl",
    "stoploss": "sl",
    "broker": "broker",
    "asset_class": "asset_class",
}


def _normalize_header(raw: str) -> str:
    cleaned = raw.strip().lower().replace(".", "").replace(" ", "_")
    return _HEADER_ALIASES.get(cleaned, cleaned)


def _parse_optional_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    val = raw.strip().replace(",", "")
    if not val or val.lower() in {"na", "n/a", "none", "null", "-"}:
        return None
    parsed = float(val)
    if parsed <= 0:
        return None
    return parsed


def parse_holdings_csv(csv_text: str) -> list[ParsedHoldingRow]:
    """Parse broker-agnostic CSV text strictly in memory."""
    stripped = csv_text.strip()
    if not stripped:
        raise ValueError("Uploaded CSV is empty.")

    reader = csv.DictReader(io.StringIO(stripped))
    if not reader.fieldnames:
        raise ValueError("CSV header row is missing.")

    normalized_map = {orig: _normalize_header(orig) for orig in reader.fieldnames}
    present_fields = set(normalized_map.values())
    required = {"symbol", "qty", "avg_price"}
    missing = required - present_fields
    if missing:
        raise ValueError(f"CSV missing required columns: {', '.join(sorted(missing))}")

    rows: list[ParsedHoldingRow] = []
    for idx, raw_row in enumerate(reader, start=2):
        norm_row = {normalized_map[k]: (v.strip() if v is not None else "") for k, v in raw_row.items() if k is not None}
        symbol = norm_row.get("symbol", "").upper()
        if not symbol:
            continue
        try:
            qty = float(norm_row["qty"].replace(",", ""))
            avg_price = float(norm_row["avg_price"].replace(",", ""))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Invalid numeric qty/avg_price on CSV row {idx} for {symbol}.") from exc

        if qty <= 0 or avg_price <= 0:
            raise ValueError(f"qty and avg_price must be positive on CSV row {idx} for {symbol}.")

        rows.append(
            ParsedHoldingRow(
                symbol=symbol,
                qty=qty,
                avg_price=avg_price,
                market_price=_parse_optional_float(norm_row.get("market_price")),
                sector=(norm_row.get("sector") or None),
                sl=_parse_optional_float(norm_row.get("sl")),
                broker=(norm_row.get("broker") or None),
                asset_class=(norm_row.get("asset_class") or None),
            )
        )

    if not rows:
        raise ValueError("CSV contains no valid holding rows.")
    return rows


def _infer_asset_class(row: ParsedHoldingRow, quote: MarketQuote | None) -> str:
    if row.asset_class:
        upper = row.asset_class.upper()
        if upper in {"STOCK", "ETF", "CASH"}:
            return upper
    if quote and quote.asset_class in {"STOCK", "ETF"}:
        return quote.asset_class
    sym = row.symbol.upper()
    if sym.endswith(("ETF", "ETF.NS", "BEES", "BEES.NS")) or "ETF" in sym:
        return "ETF"
    return "STOCK"


def _build_markdown(report: PortfolioAuditReport) -> str:
    s = report.executive_summary
    lines = [
        "# Independent Portfolio Audit Report",
        "",
        "## Executive Summary",
        f"- **Total Portfolio Value:** ₹{s.total_value_inr:,.2f}",
        f"- **Total Cost Basis:** ₹{s.total_cost_inr:,.2f}",
        f"- **Unrealized P&L:** ₹{s.unrealized_pnl_inr:,.2f} ({s.unrealized_pnl_pct:+.2f}%)",
        f"- **Allocation (Stock / ETF / Cash):** {s.stock_pct:.1f}% / {s.etf_pct:.1f}% / {s.cash_pct:.1f}%",
        f"- **Overall Risk Status:** `{s.overall_risk_status}`",
        f"- **Concentration Flags:** {', '.join(s.concentration_flags) if s.concentration_flags else 'None'}",
        "",
        "## Per-Holding Audit",
        "| Symbol | Qty | Avg Cost | Market Price | P&L % | Weight % | Risk Flag | Action |",
        "|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for h in report.holdings:
        mp = f"₹{h.market_price:,.2f}" if h.market_price is not None else "N/A"
        lines.append(
            f"| {h.symbol} | {h.qty:g} | ₹{h.avg_cost:,.2f} | {mp} | "
            f"{h.pnl_pct:+.2f}% | {h.weight_pct:.1f}% | {h.risk_flag} | {h.recommended_action} |"
        )
    if report.priority_action_plan:
        lines.extend(["", "## Priority Action Plan"])
        for step in report.priority_action_plan:
            lines.append(
                f"{step.priority}. **{step.action} {step.symbol}** "
                f"(Qty: {step.suggested_qty}, Est. ₹{step.estimated_value_inr:,.2f}) — {step.rationale}"
            )
    if report.data_metadata_gaps:
        lines.extend(["", "## Data & Metadata Gaps"])
        for gap in report.data_metadata_gaps:
            lines.append(f"- {gap}")
    return "\n".join(lines)


def run_stateless_portfolio_audit(
    csv_text: str,
    *,
    market_quotes: dict[str, MarketQuote] | None = None,
    cash_balance: float = 0.0,
    max_stock_allocation_pct: float = 30.0,
    max_sector_allocation_pct: float = 40.0,
    inav_max_premium_pct: float = 2.0,
    include_hinglish: bool = False,
    include_markdown: bool = False,
) -> PortfolioAuditReport:
    """Run a completely stateless audit relative to the uploaded CSV's own total value."""
    rows = parse_holdings_csv(csv_text)
    quotes = market_quotes or {}

    valuations: list[tuple[ParsedHoldingRow, MarketQuote | None, str, str, float | None, float, float]] = []
    holdings_total_value = 0.0
    total_cost = 0.0

    for row in rows:
        quote = quotes.get(row.symbol)
        asset_class = _infer_asset_class(row, quote)
        sector = row.sector or (quote.sector if quote and quote.sector else None) or "UNKNOWN"
        market_price = row.market_price if row.market_price is not None else (quote.market_price if quote else None)

        cost_val = row.qty * row.avg_price
        valuation_price = market_price if market_price is not None else row.avg_price
        curr_val = row.qty * valuation_price
        total_cost += cost_val
        holdings_total_value += curr_val
        valuations.append((row, quote, asset_class, sector, market_price, cost_val, curr_val))

    total_portfolio_value = holdings_total_value + max(cash_balance, 0.0)
    if total_portfolio_value <= 0:
        raise ValueError("Computed portfolio value must be greater than zero.")

    sector_weights: dict[str, float] = {}
    stock_val = 0.0
    etf_val = 0.0
    data_gaps: list[str] = []
    concentration_flags: list[str] = []
    audit_items: list[HoldingAuditItem] = []
    action_steps: list[PriorityActionStep] = []

    for row, quote, asset_class, sector, market_price, cost_val, curr_val in valuations:
        weight_pct = (curr_val / total_portfolio_value) * 100.0
        sector_weights[sector] = sector_weights.get(sector, 0.0) + weight_pct
        if asset_class == "ETF":
            etf_val += curr_val
        else:
            stock_val += curr_val

        pnl_inr = curr_val - cost_val
        pnl_pct = (pnl_inr / cost_val) * 100.0 if cost_val > 0 else 0.0
        trend_status = quote.trend_status if quote else "UNKNOWN"

        if row.sl is None and asset_class == "STOCK":
            data_gaps.append(f"{row.symbol}: Missing stop-loss (SL) level.")
        if quote is not None and not quote.is_known_instrument:
            data_gaps.append(f"{row.symbol}: Symbol not in local tracked instrument master.")
        if quote is not None and quote.is_stale:
            data_gaps.append(f"{row.symbol}: Market EOD/iNAV data is stale.")
        if market_price is None:
            data_gaps.append(f"{row.symbol}: Missing live/EOD market price; valued at avg cost.")

        inav_premium_pct: float | None = None
        if asset_class == "ETF" and quote and quote.inav_value and quote.inav_value > 0 and market_price:
            inav_premium_pct = ((market_price - quote.inav_value) / quote.inav_value) * 100.0

        # Deterministic risk & action classification
        risk_flag = "NONE"
        action: RecommendedAction = "HOLD"
        reason = "Position is within concentration and risk limits."
        reason_hi = "Position risk aur allocation limits ke andar hai."

        if market_price is None:
            risk_flag = "MISSING_MARKET_PRICE"
            action = "REVIEW_MISSING_DATA"
            reason = "Market price is unavailable; verify LTP/EOD price before acting."
            reason_hi = "Market price uplabdh nahi hai; action lene se pehle LTP check karein."
        elif row.sl is not None and market_price <= row.sl:
            risk_flag = "SL_BREACHED"
            action = "EXIT"
            reason = f"Market price (₹{market_price:,.2f}) breached stop-loss (₹{row.sl:,.2f})."
            reason_hi = f"Market price (₹{market_price:,.2f}) stop-loss (₹{row.sl:,.2f}) ke neeche hai; exit karein."
        elif asset_class == "STOCK" and weight_pct > max_stock_allocation_pct:
            risk_flag = "STOCK_OVERWEIGHT"
            action = "SELL_ON_RISE"
            concentration_flags.append(
                f"{row.symbol} weight {weight_pct:.1f}% exceeds {max_stock_allocation_pct:.1f}% cap"
            )
            reason = (
                f"Single-stock weight ({weight_pct:.1f}%) exceeds {max_stock_allocation_pct:.1f}% limit; "
                "trim exposure on strength."
            )
            reason_hi = (
                f"{row.symbol} ka weight ({weight_pct:.1f}%) {max_stock_allocation_pct:.1f}% cap se zyada hai; "
                "ubhaar par hissa kam karein."
            )
        elif pnl_pct <= -10.0 and row.sl is None:
            risk_flag = "UNPROTECTED_LOSS"
            action = "SELL_ON_RISE"
            reason = f"Unrealized loss is {pnl_pct:.1f}% with no stop-loss defined."
            reason_hi = f"Loss {pnl_pct:.1f}% hai aur koi stop-loss set nahi hai."
        elif row.sl is None and asset_class == "STOCK":
            risk_flag = "MISSING_SL"
            action = "TIGHTEN_SL"
            reason = "No stop-loss recorded; define a hard SL to cap downside."
            reason_hi = "Stop-loss missing hai; nuksan rokne ke liye hard SL set karein."
        elif inav_premium_pct is not None and inav_premium_pct > inav_max_premium_pct:
            risk_flag = "INAV_PREMIUM_HIGH"
            action = "HOLD"
            reason = f"ETF trades at {inav_premium_pct:.2f}% premium to iNAV (above {inav_max_premium_pct:.1f}%); avoid adding."
            reason_hi = f"ETF iNAV se {inav_premium_pct:.2f}% mehenga hai; naya add na karein."
        else:
            near_sl_by_stop = (
                row.sl is not None
                and market_price > row.sl
                and ((market_price - row.sl) / row.sl) * 100.0 <= 5.0
            )
            near_sl_by_drawdown = -20.0 <= pnl_pct <= -15.0
            if near_sl_by_stop or near_sl_by_drawdown:
                risk_flag = "NEAR_SL"
                action = "HOLD"
                if near_sl_by_stop and near_sl_by_drawdown:
                    reason = (
                        f"Market price (₹{market_price:,.2f}) is within 5% of stop-loss (₹{row.sl:,.2f}) "
                        f"and down {abs(pnl_pct):.2f}% from avg cost; hold with tight watch."
                    )
                    reason_hi = (
                        f"Market price (₹{market_price:,.2f}) stop-loss (₹{row.sl:,.2f}) ke 5% ke andar hai "
                        f"aur {abs(pnl_pct):.2f}% neeche hai; dhyan se hold karein."
                    )
                elif near_sl_by_stop and row.sl is not None:
                    dist_pct = ((market_price - row.sl) / row.sl) * 100.0
                    reason = (
                        f"Market price (₹{market_price:,.2f}) is only {dist_pct:.2f}% above "
                        f"stop-loss (₹{row.sl:,.2f}); hold with tight watch."
                    )
                    reason_hi = (
                        f"Market price (₹{market_price:,.2f}) stop-loss (₹{row.sl:,.2f}) se sirf "
                        f"{dist_pct:.2f}% upar hai; dhyan se hold karein."
                    )
                else:
                    reason = (
                        f"Holding is down {abs(pnl_pct):.2f}% from avg cost (15%–20% drawdown zone); "
                        "hold with tight watch near SL."
                    )
                    reason_hi = (
                        f"Holding avg cost se {abs(pnl_pct):.2f}% neeche hai; "
                        "SL ke paas dhyan se hold karein."
                    )

        audit_items.append(
            HoldingAuditItem(
                symbol=row.symbol,
                asset_class=asset_class,
                sector=sector,
                qty=row.qty,
                avg_cost=round(row.avg_price, 2),
                market_price=round(market_price, 2) if market_price is not None else None,
                current_value=round(curr_val, 2),
                pnl_inr=round(pnl_inr, 2),
                pnl_pct=round(pnl_pct, 2),
                weight_pct=round(weight_pct, 2),
                trend_sector_status=trend_status,
                risk_flag=risk_flag,
                recommended_action=action,
                reason=reason,
                reason_hinglish=reason_hi if include_hinglish else None,
            )
        )

        # Build concrete priority action steps for non-HOLD items
        if action == "EXIT":
            action_steps.append(
                PriorityActionStep(
                    priority=1,
                    symbol=row.symbol,
                    action="EXIT",
                    suggested_qty=int(math.ceil(row.qty)),
                    estimated_value_inr=round(curr_val, 2),
                    rationale=reason,
                )
            )
        elif action == "SELL_ON_RISE":
            if risk_flag == "STOCK_OVERWEIGHT" and market_price:
                target_val = (max_stock_allocation_pct / 100.0) * total_portfolio_value
                excess_val = max(curr_val - target_val, 0.0)
                trim_qty = max(1, min(int(row.qty), int(math.ceil(excess_val / market_price))))
                est_val = trim_qty * market_price
            else:
                trim_qty = int(math.ceil(row.qty))
                est_val = curr_val
            action_steps.append(
                PriorityActionStep(
                    priority=2,
                    symbol=row.symbol,
                    action="SELL_ON_RISE",
                    suggested_qty=trim_qty,
                    estimated_value_inr=round(est_val, 2),
                    rationale=reason,
                )
            )
        elif action in {"TIGHTEN_SL", "REVIEW_MISSING_DATA"}:
            action_steps.append(
                PriorityActionStep(
                    priority=3,
                    symbol=row.symbol,
                    action=action,
                    suggested_qty=int(math.ceil(row.qty)),
                    estimated_value_inr=round(curr_val, 2),
                    rationale=reason,
                )
            )

    for sec, sec_wt in sorted(sector_weights.items()):
        if sec != "UNKNOWN" and sec_wt > max_sector_allocation_pct:
            concentration_flags.append(
                f"Sector {sec} weight {sec_wt:.1f}% exceeds {max_sector_allocation_pct:.1f}% cap"
            )

    action_steps.sort(key=lambda x: (x.priority, -x.estimated_value_inr))
    for idx, step in enumerate(action_steps, start=1):
        step.priority = idx

    unrealized_pnl = holdings_total_value - total_cost
    unrealized_pnl_pct = (unrealized_pnl / total_cost) * 100.0 if total_cost > 0 else 0.0

    has_exit = any(item.recommended_action == "EXIT" for item in audit_items)
    if has_exit or len(concentration_flags) >= 2:
        overall_risk: Literal["HEALTHY", "CAUTION", "HIGH_RISK"] = "HIGH_RISK"
    elif concentration_flags or any(item.risk_flag != "NONE" for item in audit_items):
        overall_risk = "CAUTION"
    else:
        overall_risk = "HEALTHY"

    summary = ExecutiveSummary(
        total_value_inr=round(total_portfolio_value, 2),
        total_cost_inr=round(total_cost, 2),
        unrealized_pnl_inr=round(unrealized_pnl, 2),
        unrealized_pnl_pct=round(unrealized_pnl_pct, 2),
        stock_pct=round((stock_val / total_portfolio_value) * 100.0, 2),
        etf_pct=round((etf_val / total_portfolio_value) * 100.0, 2),
        cash_pct=round((max(cash_balance, 0.0) / total_portfolio_value) * 100.0, 2),
        concentration_flags=concentration_flags,
        overall_risk_status=overall_risk,
    )

    report = PortfolioAuditReport(
        executive_summary=summary,
        holdings=audit_items,
        priority_action_plan=action_steps,
        data_metadata_gaps=data_gaps,
        thresholds_used={
            "max_stock_allocation_pct": max_stock_allocation_pct,
            "max_sector_allocation_pct": max_sector_allocation_pct,
            "inav_max_premium_pct": inav_max_premium_pct,
        },
    )
    if include_markdown:
        report.markdown_report = _build_markdown(report)
    return report

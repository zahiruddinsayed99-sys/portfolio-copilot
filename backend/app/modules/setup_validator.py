from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class ValidationRequest:
    strategy: str  # OPTIONS_SCALPING | OPTIONS_INTRADAY | EQUITY_POSITIONAL
    direction: str  # CE | PE | BUY
    htf_ema_aligned: bool
    vwap_ok: bool
    confirmation_candle_closed: bool
    is_extended: bool
    entry_price: Optional[float]
    stop_loss: Optional[float]
    swing_level: Optional[float]  # swing low for CE/BUY/PE premium chart
    target_price: Optional[float]
    capital: float = 15000.0
    risk_per_trade_pct: float = 0.5
    max_sl_pct_of_entry: float = 20.0
    min_rr: float = 1.5
    daily_loss_hit: bool = False
    trades_taken_today: int = 0
    max_trades_per_day: int = 2


@dataclass(frozen=True)
class ValidationResult:
    verdict: str  # TRADE VALIDATED | WAIT | AVOID | REVISE ENTRY | REVISE STOP-LOSS | RISK BLOCKED | DATA UNAVAILABLE
    risk_per_unit: float
    sl_pct_of_entry: float
    rr_ratio: float
    suggested_qty: int
    max_risk_inr: float
    r_levels: Dict[str, float] = field(default_factory=dict)
    missing_fields: List[str] = field(default_factory=list)
    kya_ho_raha_hai: str = ""
    abhi_kya_karein: str = ""
    next_trigger: str = ""
    invalidation: str = ""


@dataclass(frozen=True)
class ActiveTradeAdvice:
    status: str  # HOLD | TRAIL_SL | PARTIAL_BOOK_AND_TRAIL | EXIT_SL | EXIT_TARGET | EXIT_TIME | EXIT_STRUCTURE
    current_r: float
    suggested_trailing_sl: float
    next_milestone: str
    r_levels: Dict[str, float]
    abhi_kya_karein: str
    exit_kab_lein: str


@dataclass(frozen=True)
class TradeRecap:
    realized_pnl_per_unit: float
    realized_pnl_total: float
    actual_r: float
    rule_status: str  # FOLLOWED | DEVIATION
    coaching_note: str


def compute_r_levels(entry: float, sl: float, max_r: int = 4) -> Dict[str, float]:
    """Calculate 1R, 2R, 3R, 4R target levels for trend riding (long/premium buying)."""
    risk = entry - sl
    if risk <= 0:
        return {}
    return {f"{r}R": round(entry + (risk * r), 2) for r in range(1, max_r + 1)}


def validate_manual_setup(req: ValidationRequest) -> ValidationResult:
    """Stateless Manual Mode setup validator covering Stages 1-4 & 8 of the trade lifecycle."""
    # Stage 1 & 8: Daily Safety & Overtrading Guards
    if req.daily_loss_hit:
        return ValidationResult(
            verdict="RISK BLOCKED",
            risk_per_unit=0.0,
            sl_pct_of_entry=0.0,
            rr_ratio=0.0,
            suggested_qty=0,
            max_risk_inr=0.0,
            kya_ho_raha_hai="Aaj ka daily loss limit hit ho chuka hai.",
            abhi_kya_karein="Aaj aur koi trade mat lein. Terminal band karein.",
            next_trigger="Next trading session mein fresh start karein.",
            invalidation="Daily loss limit ke baad trading revenge trade ban jata hai.",
        )

    if req.strategy in ("OPTIONS_SCALPING", "OPTIONS_INTRADAY") and req.trades_taken_today >= req.max_trades_per_day:
        return ValidationResult(
            verdict="RISK BLOCKED",
            risk_per_unit=0.0,
            sl_pct_of_entry=0.0,
            rr_ratio=0.0,
            suggested_qty=0,
            max_risk_inr=0.0,
            kya_ho_raha_hai=f"Aaj ke max {req.max_trades_per_day} trades poore ho chuke hain.",
            abhi_kya_karein="Overtrading avoid karein; aaj naya entry mat lein.",
            next_trigger="Kal naye session mein fresh setups validate karein.",
            invalidation="Max trade count rule discipline bachata hai.",
        )

    missing: List[str] = []
    if req.entry_price is None or req.entry_price <= 0:
        missing.append("entry_price")
    if req.stop_loss is None or req.stop_loss <= 0:
        missing.append("stop_loss")
    if req.swing_level is None or req.swing_level <= 0:
        missing.append("swing_level")
    if req.target_price is None or req.target_price <= 0:
        missing.append("target_price")

    if missing:
        return ValidationResult(
            verdict="DATA UNAVAILABLE",
            risk_per_unit=0.0,
            sl_pct_of_entry=0.0,
            rr_ratio=0.0,
            suggested_qty=0,
            max_risk_inr=0.0,
            missing_fields=missing,
            kya_ho_raha_hai="Zaroori price levels fill nahi kiye gaye hain.",
            abhi_kya_karein=f"Pehle missing fields bharein: {', '.join(missing)}.",
            next_trigger="Saare numbers dalne ke baad dobara Validate karein.",
            invalidation="Incomplete data par trade lena mana hai.",
        )

    entry = float(req.entry_price)
    sl = float(req.stop_loss)
    swing = float(req.swing_level)
    target = float(req.target_price)

    risk_per_unit = round(entry - sl, 2)
    reward_per_unit = round(target - entry, 2)
    sl_pct = round((risk_per_unit / entry) * 100.0, 2) if entry > 0 else 0.0
    rr_ratio = round(reward_per_unit / risk_per_unit, 2) if risk_per_unit > 0 else 0.0
    r_levels = compute_r_levels(entry, sl, max_r=4)

    # 1. Higher Timeframe Direction
    if not req.htf_ema_aligned:
        return ValidationResult(
            verdict="AVOID",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai="Bade timeframe ka EMA 9/21/45 trend aapke trade direction ke opposite hai.",
            abhi_kya_karein="Is setup ko skip karein; counter-trend entry avoid karein.",
            next_trigger="EMA alignment wapas favour mein aane ka wait karein.",
            invalidation="Opposite trend mein entry valid nahi hai.",
        )

    # 2. VWAP Filter (Intraday)
    if req.strategy == "OPTIONS_INTRADAY" and not req.vwap_ok:
        return ValidationResult(
            verdict="AVOID",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai="Price VWAP filter ke favour mein nahi hai.",
            abhi_kya_karein="Abhi entry avoid karein.",
            next_trigger="Price VWAP ke sahi side reclaim karne ka wait karein.",
            invalidation="VWAP ke against intraday momentum weak rehta hai.",
        )

    # 3. Confirmation Candle Check
    if not req.confirmation_candle_closed:
        return ValidationResult(
            verdict="WAIT",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai="Trend sahi hai, par confirmation candle abhi close nahi hui hai.",
            abhi_kya_karein="Abhi order mat dalein; premature entry se bachein.",
            next_trigger="Confirmation candle close hone aur uska high break hone ka wait karein.",
            invalidation=f"Agar price {swing:.2f} tod de toh setup cancel.",
        )

    # 4. Extended / Late Entry Check
    if req.is_extended:
        return ValidationResult(
            verdict="REVISE ENTRY",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai="Price zone se kaafi door nikal chuka hai (late entry / chasing).",
            abhi_kya_karein="Current price par chase mat karein.",
            next_trigger="Chhote pullback ya retest ka wait karein.",
            invalidation="Bade candle ke top par SL bada ho jata hai.",
        )

    # 5. Structural SL Validation
    if sl >= entry or sl > swing:
        return ValidationResult(
            verdict="REVISE STOP-LOSS",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai=f"SL ({sl:.2f}) swing level ({swing:.2f}) ya entry ({entry:.2f}) ke hisaab se galat jagah hai.",
            abhi_kya_karein=f"SL ko structural swing level ({swing:.2f}) ke neeche set karein.",
            next_trigger="Valid SL dalne ke baad dobara validate karein.",
            invalidation="Tight ya random SL noise mein jaldi hit ho jata hai.",
        )

    # 6. Max SL Cap = 20% of Buying Price
    if sl_pct > req.max_sl_pct_of_entry:
        max_allowed_sl = round(entry * (1.0 - req.max_sl_pct_of_entry / 100.0), 2)
        return ValidationResult(
            verdict="RISK BLOCKED",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai=f"SL risk ({sl_pct:.1f}%) aapke max cap ({req.max_sl_pct_of_entry:.0f}%) se zyada hai.",
            abhi_kya_karein=f"Entry pullback par lein ya SL ko kam se kam {max_allowed_sl:.2f} ke upar rakhein.",
            next_trigger="Chhote risk wala setup dhundhein jahan SL ≤ 20% ho.",
            invalidation="20% se bada SL ek trade mein capital ko zyada damage karta hai.",
        )

    # 7. Minimum Risk-to-Reward Check
    if rr_ratio < req.min_rr:
        return ValidationResult(
            verdict="REVISE ENTRY",
            risk_per_unit=risk_per_unit,
            sl_pct_of_entry=sl_pct,
            rr_ratio=rr_ratio,
            suggested_qty=0,
            max_risk_inr=0.0,
            r_levels=r_levels,
            kya_ho_raha_hai=f"Risk-to-Reward ({rr_ratio:.2f}) minimum {req.min_rr:.1f} se kam hai.",
            abhi_kya_karein="Better entry price ka wait karein ya setup skip karein.",
            next_trigger=f"Kam se kam 1.5R–2R ({r_levels.get('1R', 0):.2f}–{r_levels.get('2R', 0):.2f}) room milne par hi lein.",
            invalidation="Low RR setup long-term mein profitable nahi hota.",
        )

    max_risk_inr = round(req.capital * (req.risk_per_trade_pct / 100.0), 2)
    suggested_qty = int(max_risk_inr // risk_per_unit) if risk_per_unit > 0 else 0

    return ValidationResult(
        verdict="TRADE VALIDATED",
        risk_per_unit=risk_per_unit,
        sl_pct_of_entry=sl_pct,
        rr_ratio=rr_ratio,
        suggested_qty=suggested_qty,
        max_risk_inr=max_risk_inr,
        r_levels=r_levels,
        kya_ho_raha_hai=f"Saare safety gates pass hain (SL {sl_pct:.1f}% ≤ 20%, RR 1:{rr_ratio:.2f}).",
        abhi_kya_karein="Broker app mein manually Limit order dalein aur turant hard SL lagayein.",
        next_trigger=f"1R ({r_levels['1R']}) hit hone par SL ko Entry ({entry:.2f}) par trail karein.",
        invalidation=f"Price {sl:.2f} hit kare toh bina delay exit lein.",
    )


def evaluate_active_trade(
    *,
    entry_price: float,
    initial_sl: float,
    current_price: float,
    target_price: Optional[float] = None,
    near_session_close: bool = False,
    structure_broken: bool = False,
) -> ActiveTradeAdvice:
    """Stages 5 & 6: Trend-riding advisor with time-based & structure-break exits."""
    risk = entry_price - initial_sl
    if risk <= 0:
        return ActiveTradeAdvice(
            status="EXIT_SL",
            current_r=0.0,
            suggested_trailing_sl=initial_sl,
            next_milestone="N/A",
            r_levels={},
            abhi_kya_karein="Invalid SL/Entry input. Verify numbers.",
            exit_kab_lein="Entry ke neeche SL verify karein.",
        )

    r_levels = compute_r_levels(entry_price, initial_sl, max_r=4)
    current_r = round((current_price - entry_price) / risk, 2)

    if current_price <= initial_sl:
        return ActiveTradeAdvice(
            status="EXIT_SL",
            current_r=current_r,
            suggested_trailing_sl=initial_sl,
            next_milestone="SL Hit",
            r_levels=r_levels,
            abhi_kya_karein="Hard SL hit ho chuka hai. Turant exit lein.",
            exit_kab_lein="Abhi exit (loss limit respected).",
        )

    if near_session_close:
        return ActiveTradeAdvice(
            status="EXIT_TIME",
            current_r=current_r,
            suggested_trailing_sl=round(current_price, 2),
            next_milestone="Session Close",
            r_levels=r_levels,
            abhi_kya_karein="Intraday session close hone wala hai. Same-day exit lein.",
            exit_kab_lein="Abhi exit karein; intraday options overnight hold na karein.",
        )

    if structure_broken:
        return ActiveTradeAdvice(
            status="EXIT_STRUCTURE",
            current_r=current_r,
            suggested_trailing_sl=round(current_price, 2),
            next_milestone="Structure Broken",
            r_levels=r_levels,
            abhi_kya_karein="Trend structure toot chuka hai. Profit bachane / loss kam karne ke liye exit karein.",
            exit_kab_lein="Abhi exit lein (candle close confirmation par).",
        )

    if target_price is not None and current_price >= target_price:
        return ActiveTradeAdvice(
            status="EXIT_TARGET",
            current_r=current_r,
            suggested_trailing_sl=r_levels.get("2R", entry_price),
            next_milestone="Target Achieved",
            r_levels=r_levels,
            abhi_kya_karein="Planned target hit ho gaya hai. Profit lock karein ya tight SL ke saath ride karein.",
            exit_kab_lein="Target zone par full ya major booking karein.",
        )

    if current_r >= 3.0:
        return ActiveTradeAdvice(
            status="PARTIAL_BOOK_AND_TRAIL",
            current_r=current_r,
            suggested_trailing_sl=r_levels["2R"],
            next_milestone=f"4R ({r_levels['4R']})",
            r_levels=r_levels,
            abhi_kya_karein=f"Trade strong profit (+{current_r:.2f}R) mein hai. SL ko 2R ({r_levels['2R']}) par trail karein.",
            exit_kab_lein=f"Agar price 2R ({r_levels['2R']}) tod de ya candle momentum weak ho toh exit lein.",
        )

    if current_r >= 2.0:
        return ActiveTradeAdvice(
            status="PARTIAL_BOOK_AND_TRAIL",
            current_r=current_r,
            suggested_trailing_sl=r_levels["1R"],
            next_milestone=f"3R ({r_levels['3R']})",
            r_levels=r_levels,
            abhi_kya_karein=f"+{current_r:.2f}R hit! Chahein toh partial profit book karein aur SL 1R ({r_levels['1R']}) par le aayein.",
            exit_kab_lein=f"SL 1R ({r_levels['1R']}) hit hone par remaining qty exit karein.",
        )

    if current_r >= 1.0:
        return ActiveTradeAdvice(
            status="TRAIL_SL",
            current_r=current_r,
            suggested_trailing_sl=round(entry_price, 2),
            next_milestone=f"2R ({r_levels['2R']})",
            r_levels=r_levels,
            abhi_kya_karein=f"+{current_r:.2f}R hit! Ab SL ko Cost/Entry ({entry_price:.2f}) par trail kar dein (Risk-Free Trade).",
            exit_kab_lein=f"Agar wapas Entry ({entry_price:.2f}) aaye toh break-even exit.",
        )

    return ActiveTradeAdvice(
        status="HOLD",
        current_r=current_r,
        suggested_trailing_sl=initial_sl,
        next_milestone=f"1R ({r_levels['1R']})",
        r_levels=r_levels,
        abhi_kya_karein=f"Trade abhi +{current_r:.2f}R par hai. Initial SL ({initial_sl:.2f}) maintain karein aur 1R ka wait karein.",
        exit_kab_lein=f"Initial SL ({initial_sl:.2f}) hit hone par ya session close se pehle exit karein.",
    )


def build_trade_recap(
    *,
    entry_price: float,
    initial_sl: float,
    exit_price: float,
    qty: int,
    followed_plan: bool,
    charges_inr: float = 0.0,
) -> TradeRecap:
    """Stage 7: Stateless post-trade recap & compliance check."""
    risk = entry_price - initial_sl
    pnl_per_unit = round(exit_price - entry_price, 2)
    pnl_total = round((pnl_per_unit * qty) - charges_inr, 2)
    actual_r = round(pnl_per_unit / risk, 2) if risk > 0 else 0.0
    status = "FOLLOWED" if followed_plan else "DEVIATION"
    note = (
        f"Plan follow hua. Actual R: {actual_r:+.2f}R, Net P&L: ₹{pnl_total:,.2f}."
        if followed_plan
        else f"Rule deviation record hua. Actual R: {actual_r:+.2f}R, Net P&L: ₹{pnl_total:,.2f}. Next trade mein SL & entry rule follow karein."
    )
    return TradeRecap(
        realized_pnl_per_unit=pnl_per_unit,
        realized_pnl_total=pnl_total,
        actual_r=actual_r,
        rule_status=status,
        coaching_note=note,
    )

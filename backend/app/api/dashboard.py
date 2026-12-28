from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.db.models import DecisionLock, Instrument, PortfolioHWM, Position, SyncRun
from backend.app.db.session import get_db

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


@router.get("/dashboard/home")
def get_home_dashboard(db: Session = Depends(get_db)):
    """Single-screen TEDI Home summary (read-only)."""
    settings = get_settings()
    hwm = db.query(PortfolioHWM).order_by(PortfolioHWM.id.desc()).first()
    positions = db.query(Position).filter(Position.status == "OPEN").all()
    active_locks = db.query(DecisionLock).filter(DecisionLock.status == "ACTIVE").all()
    latest_run = (
        db.query(SyncRun)
        .filter(SyncRun.job_name == "eod_sync", SyncRun.status == "SUCCESS")
        .order_by(SyncRun.run_date.desc(), SyncRun.id.desc())
        .first()
    )

    invested = sum(p.qty * p.avg_price for p in positions)
    portfolio_value = hwm.current_value if hwm else settings.total_capital
    available_cash = max(0.0, settings.total_capital - invested)
    defensive_mode = bool(hwm.defensive_mode) if hwm else False

    return {
        "mode": "PAPER_FORWARD_TEST",
        "capital_plan": settings.total_capital,
        "portfolio_value": round(portfolio_value, 2),
        "available_cash": round(available_cash, 2),
        "market_regime": "NEUTRAL",
        "defensive_mode": defensive_mode,
        "drawdown_pct": round(hwm.drawdown_pct, 2) if hwm else 0.0,
        "active_positions": len(positions),
        "active_decision_locks": len(active_locks),
        "last_eod_sync": latest_run.run_date.isoformat() if latest_run else None,
        "today_decision": (
            "No action required today."
            if not active_locks
            else f"{len(active_locks)} active decision lock(s) ready for review."
        ),
        "what_to_avoid": (
            ["Defensive Mode active: pause fresh stock buys."] if defensive_mode else []
        ),
    }


@router.get("/portfolio/holdings")
def get_holdings(db: Session = Depends(get_db)):
    """List current open personal holdings."""
    rows = (
        db.query(Position, Instrument)
        .join(Instrument, Position.instrument_id == Instrument.id)
        .filter(Position.status == "OPEN")
        .all()
    )
    return {
        "holdings": [
            {
                "id": pos.id,
                "symbol": inst.symbol,
                "name": inst.name,
                "asset_class": inst.asset_class,
                "qty": pos.qty,
                "avg_price": pos.avg_price,
                "realized_pnl": pos.realized_pnl,
            }
            for pos, inst in rows
        ]
    }


@router.get("/actions/locks")
def get_decision_locks(status: str = "ACTIVE", db: Session = Depends(get_db)):
    """Return Decision Locks filtered by status."""
    locks = db.query(DecisionLock).filter(DecisionLock.status == status.upper()).all()
    return {
        "locks": [
            {
                "id": lk.id,
                "instrument_id": lk.instrument_id,
                "action": lk.action,
                "entry_low": lk.entry_low,
                "entry_high": lk.entry_high,
                "max_qty": lk.max_qty,
                "hard_sl": lk.hard_sl,
                "max_risk_inr": lk.max_risk_inr,
                "expires_at": lk.expires_at.isoformat() if lk.expires_at else None,
                "status": lk.status,
            }
            for lk in locks
        ]
    }


@router.get("/settings")
def get_active_settings():
    """Return locked Month-1 deterministic configuration."""
    s = get_settings()
    return {
        "total_capital": s.total_capital,
        "max_risk_per_trade_pct": s.max_risk_per_trade_pct,
        "max_active_stocks": s.max_active_stocks,
        "min_order_value": s.min_order_value,
        "min_etf_order_value": s.min_etf_order_value,
        "drift_band_pct": s.drift_band_pct,
        "inav_max_premium_pct": s.inav_max_premium_pct,
        "max_drawdown_hwm_pct": s.max_drawdown_hwm_pct,
        "max_stock_allocation_pct": s.max_stock_allocation_pct,
        "max_sector_allocation_pct": s.max_sector_allocation_pct,
        "decision_lock_expiry_sessions": s.decision_lock_expiry_sessions,
        "api_port": s.api_port,
    }
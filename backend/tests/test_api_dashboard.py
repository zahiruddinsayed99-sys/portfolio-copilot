"""Tests for dashboard API routes and reporting.py."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.db.models import DecisionLock, Instrument, PortfolioHWM, Position, SyncRun
from backend.app.db.seed_instruments import seed_instruments
from backend.app.db.session import get_session_factory, init_db
from backend.app.main import create_app
from backend.app.modules.decision_intel import rank_daily_decisions
from backend.app.modules.discipline import ComplianceEvent, build_weekly_discipline_report
from backend.app.modules.reporting import build_daily_digest, format_weekly_markdown
from backend.app.modules.stock_intel import StockAction, StockSignal, Urgency


def test_dashboard_api_endpoints(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "dashboard_api_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    engine = init_db(db_url)
    SessionLocal = get_session_factory(engine)
    with SessionLocal() as session:
        seed_instruments(session)
        inst = session.scalar(select(Instrument).where(Instrument.symbol == "GOLDIETF.NS"))
        assert inst is not None

        session.add(
            PortfolioHWM(
                as_of_date=date(2026, 12, 24),
                peak_value=15000.0,
                current_value=13700.0,
                drawdown_pct=8.67,
                defensive_mode=True,
            )
        )
        session.add(
            Position(
                instrument_id=inst.id,
                qty=20,
                avg_price=60.0,
                realized_pnl=0.0,
                status="OPEN",
            )
        )
        session.add(
            DecisionLock(
                instrument_id=inst.id,
                action="BUY_DIP",
                entry_low=59.5,
                entry_high=61.0,
                max_qty=10,
                hard_sl=57.0,
                max_risk_inr=30.0,
                invalidation_condition="Close below 57",
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
                status="ACTIVE",
            )
        )
        session.commit()
    engine.dispose()

    app = create_app()
    client = TestClient(app)

    home_resp = client.get("/api/v1/dashboard/home")
    assert home_resp.status_code == 200
    home = home_resp.json()
    assert home["capital_plan"] == 15000.0
    assert home["portfolio_value"] == 13700.0
    assert home["available_cash"] == 13800.0
    assert home["defensive_mode"] is True
    assert home["active_positions"] == 1
    assert home["active_decision_locks"] == 1
    assert home["last_eod_sync"] is None
    assert len(home["what_to_avoid"]) == 1

    holdings_resp = client.get("/api/v1/portfolio/holdings")
    assert holdings_resp.status_code == 200
    holdings = holdings_resp.json()["holdings"]
    assert len(holdings) == 1
    assert holdings[0]["symbol"] == "GOLDIETF.NS"
    assert holdings[0]["qty"] == 20

    locks_resp = client.get("/api/v1/actions/locks?status=ACTIVE")
    assert locks_resp.status_code == 200
    locks = locks_resp.json()["locks"]
    assert len(locks) == 1
    assert locks[0]["action"] == "BUY_DIP"
    assert locks[0]["max_qty"] == 10

    settings_resp = client.get("/api/v1/settings")
    assert settings_resp.status_code == 200
    cfg = settings_resp.json()
    assert cfg["total_capital"] == 15000.0
    assert cfg["max_risk_per_trade_pct"] == 1.25
    assert cfg["drift_band_pct"] == 5.0
    assert cfg["api_port"] == 8010


def test_dashboard_home_last_eod_sync(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "dashboard_sync_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    engine = init_db(db_url)
    SessionLocal = get_session_factory(engine)
    with SessionLocal() as session:
        session.add_all(
            [
                SyncRun(
                    run_date=date(2026, 12, 20),
                    job_name="eod_sync",
                    status="SUCCESS",
                ),
                SyncRun(
                    run_date=date(2026, 12, 24),
                    job_name="eod_sync",
                    status="SUCCESS",
                ),
                SyncRun(
                    run_date=date(2026, 12, 25),
                    job_name="eod_sync",
                    status="FAILED",
                ),
                SyncRun(
                    run_date=date(2026, 12, 26),
                    job_name="other_job",
                    status="SUCCESS",
                ),
            ]
        )
        session.commit()
    engine.dispose()

    app = create_app()
    client = TestClient(app)

    home_resp = client.get("/api/v1/dashboard/home")
    assert home_resp.status_code == 200
    assert home_resp.json()["last_eod_sync"] == "2026-12-24"


def test_reporting_daily_digest_and_weekly_markdown() -> None:
    sig = StockSignal(
        symbol="GOLDIETF.NS",
        action=StockAction.BUY_DIP,
        urgency=Urgency.NORMAL,
        suggested_qty=10,
        entry_low=60.0,
        entry_high=61.0,
        hard_sl=57.0,
        max_risk_inr=35.0,
        reason_en="ETF trend bullish and iNAV fresh.",
        reason_hi="ETF trend bullish hai aur iNAV fresh hai.",
    )
    decision = rank_daily_decisions([sig])
    digest = build_daily_digest(
        market_regime="BEARISH",
        portfolio_value=14800.0,
        available_cash=5000.0,
        defensive_mode=True,
        decision=decision,
        blocked_reasons=["MAFANG.NS premium > 2.0%"],
    )
    assert digest.primary_action_type == "BUY_DIP"
    assert digest.primary_symbol == "GOLDIETF.NS"
    assert "Defensive Mode active: no fresh stock buys." in digest.what_to_avoid

    weekly_report = build_weekly_discipline_report(
        [ComplianceEvent("FOLLOWED", "GOLDIETF.NS")]
    )
    md = format_weekly_markdown(weekly_report, extra={"Regime": "BEARISH"})
    assert "# Weekly Portfolio Review" in md
    assert "100.0%" in md
    assert "**Regime:** BEARISH" in md

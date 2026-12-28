"""Tests for stateless 3rd-party portfolio CSV audit and zero DB side effects."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.db.models import DecisionLock, Instrument, PortfolioHWM, Position
from backend.app.db.seed_instruments import seed_instruments
from backend.app.db.session import get_session_factory, init_db
from backend.app.main import create_app
from backend.app.modules.portfolio_audit import run_stateless_portfolio_audit


def test_stateless_audit_uses_csv_own_total_value() -> None:
    # 3rd-party portfolio worth ₹5,00,000 (completely independent of ₹15,000 settings.total_capital)
    csv_text = "\n".join(
        [
            "symbol,qty,avg_price,market_price,sector,sl,broker",
            "RELIANCE,100,2400,2500,ENERGY,2300,Zerodha",
            "TCS,25,3800,4000,IT,,Zerodha",
            "SENSEXIETF.NS,150,900,1000,BROAD_MARKET,,Zerodha",
        ]
    )
    report = run_stateless_portfolio_audit(
        csv_text,
        max_stock_allocation_pct=30.0,
        max_sector_allocation_pct=40.0,
        include_hinglish=True,
        include_markdown=True,
    )

    summary = report.executive_summary
    assert summary.total_value_inr == 500000.0
    assert summary.total_cost_inr == 470000.0
    assert summary.unrealized_pnl_inr == 30000.0
    assert summary.stock_pct == 70.0
    assert summary.etf_pct == 30.0
    assert summary.cash_pct == 0.0

    # RELIANCE is ₹2,50,000 / ₹5,00,000 = 50% > 30% stock cap and > 40% sector cap
    rel = next(h for h in report.holdings if h.symbol == "RELIANCE")
    assert rel.weight_pct == 50.0
    assert rel.risk_flag == "STOCK_OVERWEIGHT"
    assert rel.recommended_action == "SELL_ON_RISE"
    assert rel.reason_hinglish is not None

    # TCS has missing SL
    tcs = next(h for h in report.holdings if h.symbol == "TCS")
    assert tcs.risk_flag == "MISSING_SL"
    assert tcs.recommended_action == "TIGHTEN_SL"

    assert any("RELIANCE" in flag for flag in summary.concentration_flags)
    assert any("ENERGY" in flag for flag in summary.concentration_flags)
    assert report.markdown_report is not None
    assert "# Independent Portfolio Audit Report" in report.markdown_report


def test_upload_csv_endpoint_has_zero_db_side_effects(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "audit_isolation.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    engine = init_db(db_url)
    SessionLocal = get_session_factory(engine)
    with SessionLocal() as session:
        seed_instruments(session)
        inst = session.scalar(select(Instrument).where(Instrument.symbol == "SENSEXIETF.NS"))
        assert inst is not None
        session.add(Position(instrument_id=inst.id, qty=5, avg_price=900.0, status="OPEN"))
        session.add(
            DecisionLock(
                instrument_id=inst.id,
                action="BUY_DIP",
                entry_low=890.0,
                entry_high=905.0,
                max_qty=5,
                hard_sl=850.0,
                max_risk_inr=200.0,
                invalidation_condition="Close below 850",
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            )
        )
        session.commit()

        before_pos = session.scalar(select(func.count(Position.id)))
        before_hwm = session.scalar(select(func.count(PortfolioHWM.id)))
        before_locks = session.scalar(select(func.count(DecisionLock.id)))

    app = create_app()
    client = TestClient(app)
    csv_payload = (
        "symbol,qty,avg_price,market_price,sector,sl\n"
        "INFY,20,1500,1400,IT,1450\n"
        "GOLDIETF.NS,50,60,65,GOLD,\n"
    )
    response = client.post(
        "/api/v1/audit/upload-csv?max_stock_allocation_pct=40&include_markdown=true",
        files={"file": ("client_portfolio.csv", csv_payload.encode("utf-8"), "text/csv")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["executive_summary"]["overall_risk_status"] == "HIGH_RISK"
    assert body["holdings"][0]["recommended_action"] == "EXIT"
    assert body["markdown_report"] is not None

    with SessionLocal() as session:
        after_pos = session.scalar(select(func.count(Position.id)))
        after_hwm = session.scalar(select(func.count(PortfolioHWM.id)))
        after_locks = session.scalar(select(func.count(DecisionLock.id)))

    engine.dispose()

    assert after_pos == before_pos == 1
    assert after_hwm == before_hwm == 0
    assert after_locks == before_locks == 1


def test_upload_malformed_csv_returns_400_cleanly(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "malformed_audit.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    app = create_app()
    client = TestClient(app)

    # Missing required avg_price column
    bad_cols = client.post(
        "/api/v1/audit/upload-csv",
        files={"file": ("bad.csv", b"symbol,qty\nTCS,10\n", "text/csv")},
    )
    assert bad_cols.status_code == 400

    # Non-numeric qty
    bad_num = client.post(
        "/api/v1/audit/upload-csv",
        files={"file": ("bad_num.csv", b"symbol,qty,avg_price\nTCS,abc,3500\n", "text/csv")},
    )
    assert bad_num.status_code == 400

    # Empty file
    empty = client.post(
        "/api/v1/audit/upload-csv",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty.status_code == 400


def test_near_sl_warning_for_close_stop_or_drawdown(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "near_sl_audit.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    csv_text = "\n".join(
        [
            "symbol,qty,avg_price,market_price,sector,sl",
            # BERGEPAINT down -19.12% from avg_cost, SL still below market_price
            "BERGEPAINT,10,500,404.40,PAINTS,380",
            # TATASTEEL down -17.31% from avg_cost, SL still below market_price
            "TATASTEEL,20,160,132.30,METALS,120",
            # INFY within 5% of SL (1450 * 1.03 = 1493.50) even though pnl > -15%
            "INFY,5,1550,1493.50,IT,1450",
            # TCS healthy
            "TCS,2,3800,4000,IT,3500",
            # NIFTYBEES ETF to keep single-stock weights under 30%
            "NIFTYBEES,150,240,250,BROAD_MARKET,",
        ]
    )
    report = run_stateless_portfolio_audit(csv_text)

    berge = next(h for h in report.holdings if h.symbol == "BERGEPAINT")
    assert berge.risk_flag == "NEAR_SL"
    assert berge.recommended_action == "HOLD"

    tata = next(h for h in report.holdings if h.symbol == "TATASTEEL")
    assert tata.risk_flag == "NEAR_SL"
    assert tata.recommended_action == "HOLD"

    infy = next(h for h in report.holdings if h.symbol == "INFY")
    assert infy.risk_flag == "NEAR_SL"
    assert infy.recommended_action == "HOLD"

    tcs = next(h for h in report.holdings if h.symbol == "TCS")
    assert tcs.risk_flag == "NONE"
    assert tcs.recommended_action == "HOLD"

    # overall_risk_status remains CAUTION (not HIGH_RISK) since no SL is breached
    assert report.executive_summary.overall_risk_status == "CAUTION"

    # Verify API omits null reason_hinglish / markdown_report when not requested
    app = create_app()
    client = TestClient(app)
    res = client.post(
        "/api/v1/audit/upload-csv",
        files={"file": ("near_sl.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 200
    body = res.json()
    assert "markdown_report" not in body
    assert "reason_hinglish" not in body["holdings"][0]
